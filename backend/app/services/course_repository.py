from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from typing import Any

# Matches "COMPSCI 2C03" as well as bare numbers such as the "2DM3" in "COMPSCI 1DM3 or 2DM3".
# The department group is optional; bare numbers inherit the most recent valid department.
COURSE_CODE_PATTERN = re.compile(r"\b(?:([A-Z]{2,10})\s*)?(\d[A-Z0-9]{2,4}(?:\s*A/B)?)\b")
HAS_LETTER_PATTERN = re.compile(r"[A-Z]")
LEVEL_PATTERN = re.compile(r"\b([1-9])")


@dataclass(slots=True)
class CourseRecord:
    code: str
    title: str
    description: str
    units: float
    level: int
    department: str
    difficulty: str
    prerequisites: list[str]
    antirequisites: list[str]
    popularity_score: float
    recency_score: float
    search_text: str
    missing_fields_filled: list[str]
    prerequisite_text: str = ""
    # Requirement groups: every group must be satisfied, any one code satisfies a group.
    prerequisite_groups: list[list[str]] = field(default_factory=list)


class CourseRepository:
    """Loads and enriches course records from the source JSON dataset."""

    def __init__(self, courses_path: Path) -> None:
        self._courses_path = courses_path

    def load(self) -> list[CourseRecord]:
        raw_courses = self._read_raw_courses()
        return self._enrich_courses(raw_courses)

    def _read_raw_courses(self) -> list[dict[str, Any]]:
        with self._courses_path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)

        if not isinstance(payload, list):
            raise ValueError("Expected a list of courses in the dataset.")

        return [item for item in payload if isinstance(item, dict)]

    def _enrich_courses(self, raw_courses: list[dict[str, Any]]) -> list[CourseRecord]:
        unit_values = [float(item["units"]) for item in raw_courses if _is_number(item.get("units"))]
        global_units = median(unit_values) if unit_values else 3.0

        department_unit_values: dict[str, list[float]] = {}
        department_level_values: dict[str, list[int]] = {}

        for item in raw_courses:
            code = _normalize_code(item.get("code", ""))
            department = _department_from_code(code)

            if department and _is_number(item.get("units")):
                department_unit_values.setdefault(department, []).append(float(item["units"]))

            inferred_level = _safe_int(item.get("level")) or _level_from_code(code)
            if department and inferred_level is not None:
                department_level_values.setdefault(department, []).append(inferred_level)

        department_unit_defaults = {
            key: float(median(values)) for key, values in department_unit_values.items() if values
        }
        department_level_defaults = {
            key: int(round(median(values))) for key, values in department_level_values.items() if values
        }

        known_departments = {
            _department_from_code(_normalize_code(item.get("code", ""))) for item in raw_courses
        }
        known_departments.discard("")

        enriched: list[CourseRecord] = []
        for item in raw_courses:
            code = _normalize_code(item.get("code", ""))
            if not code:
                continue

            title = _clean_text(item.get("title")) or f"{code} (title unavailable)"
            description = _clean_text(item.get("desc") or item.get("description"))
            department = _department_from_code(code)

            filled_fields: list[str] = []
            if not description:
                description = f"{title}. Description was missing and has been auto-filled."
                filled_fields.append("description")

            units = _safe_float(item.get("units"))
            if units is None:
                # Fill missing units from peer courses in the same department.
                units = department_unit_defaults.get(department, global_units)
                filled_fields.append("units")

            level = _safe_int(item.get("level"))
            if level is None:
                # Fill missing level from code pattern, then from department median.
                level = _level_from_code(code) or department_level_defaults.get(department, 2)
                filled_fields.append("level")

            difficulty = _difficulty_from_level(level)

            prerequisite_groups = _extract_requirement_groups(item.get("prereq"), known_departments)
            prerequisites = list(dict.fromkeys(code for group in prerequisite_groups for code in group))
            antirequisites = _extract_course_codes(item.get("antireq"), known_departments)
            popularity = _normalize_popularity(item, title, description, level)
            recency = _normalize_recency(item, title, level)

            search_text = " ".join(
                part.lower().strip()
                for part in [code, title, description, department, difficulty]
                if part
            )

            enriched.append(
                CourseRecord(
                    code=code,
                    title=title,
                    description=description,
                    units=float(units),
                    level=int(level),
                    department=department,
                    difficulty=difficulty,
                    prerequisites=prerequisites,
                    antirequisites=antirequisites,
                    popularity_score=popularity,
                    recency_score=recency,
                    search_text=search_text,
                    missing_fields_filled=filled_fields,
                    prerequisite_text=_clean_requirement_text(item.get("prereq")),
                    prerequisite_groups=prerequisite_groups,
                )
            )

        return enriched


def _normalize_code(value: Any) -> str:
    return str(value or "").upper().replace("\u00a0", " ").strip()


def _department_from_code(code: str) -> str:
    match = COURSE_CODE_PATTERN.search(code)
    return match.group(1).upper() if match else ""


def _level_from_code(code: str) -> int | None:
    match = LEVEL_PATTERN.search(code)
    return int(match.group(1)) if match else None


def _difficulty_from_level(level: int) -> str:
    if level <= 1:
        return "beginner"
    if level <= 3:
        return "intermediate"
    return "advanced"


def _extract_course_codes(text: Any, known_departments: set[str] | None = None) -> list[str]:
    """Extract course codes from free-text requirement strings.

    With ``known_departments``, words that are not real departments (for example "OR")
    are ignored, and bare numbers like "2DM3" inherit the previous department.
    """
    codes, _ = _scan_course_codes(str(text or "").upper(), known_departments, "")
    return list(dict.fromkeys(codes))


def _scan_course_codes(
    source: str,
    known_departments: set[str] | None,
    last_department: str,
) -> tuple[list[str], str]:
    found: list[str] = []
    for match in COURSE_CODE_PATTERN.finditer(source):
        department = match.group(1) or ""
        number = " ".join(match.group(2).split())

        if known_departments is None:
            if department:
                found.append(f"{department} {number}")
            continue

        if department in known_departments:
            last_department = department
        elif last_department and HAS_LETTER_PATTERN.search(number):
            department = last_department
        else:
            continue
        found.append(f"{department} {number}")
    return found, last_department


REQUIREMENT_SPLIT_PATTERN = re.compile(r";|\bAND\b")
OR_PATTERN = re.compile(r"\bOR\b")


def _extract_requirement_groups(text: Any, known_departments: set[str]) -> list[list[str]]:
    """Turn "A or B; C or D, E or F and G" into [[A, B], [C, D], [E, F], [G]].

    ";" and "and" separate requirements that are all needed. Inside one requirement, a comma
    list where several parts contain "or" is several requirements; otherwise a comma list is a
    set of alternatives ("one of A, B, C").
    """
    source = str(text or "").upper()
    groups: list[list[str]] = []
    last_department = ""

    for segment in REQUIREMENT_SPLIT_PATTERN.split(source):
        parts = segment.split(",")
        parts_with_or = sum(1 for part in parts if OR_PATTERN.search(part))
        pieces = parts if len(parts) > 1 and parts_with_or >= 2 else [segment]

        for piece in pieces:
            codes, last_department = _scan_course_codes(piece, known_departments, last_department)
            group = list(dict.fromkeys(codes))
            if group and group not in groups:
                groups.append(group)

    return groups


def _clean_requirement_text(value: Any) -> str:
    text = " ".join(str(value or "").split())
    return text.lstrip(":; ").strip()


def _normalize_popularity(item: dict[str, Any], title: str, description: str, level: int) -> float:
    for key in ("popularity", "popularity_score", "demand_score"):
        numeric = _safe_float(item.get(key))
        if numeric is not None:
            return max(0.0, min(1.0, numeric if numeric <= 1.0 else numeric / 100.0))

    text = f"{title} {description}".lower()
    score = 0.52
    if any(token in text for token in ("intro", "fundamentals", "core", "basics")):
        score += 0.18
    if any(token in text for token in ("special topics", "seminar", "independent")):
        score -= 0.10
    if level <= 2:
        score += 0.05
    if level >= 4:
        score -= 0.07

    return max(0.05, min(0.95, score))


def _normalize_recency(item: dict[str, Any], title: str, level: int) -> float:
    now_year = datetime.now(UTC).year
    for key in ("last_offered_year", "updated_year", "year"):
        year = _safe_int(item.get(key))
        if year is not None and 1970 <= year <= now_year + 1:
            age = max(0, now_year - year)
            return max(0.05, min(1.0, 1.0 - (age / 12.0)))

    text = title.lower()
    score = 0.50
    if any(token in text for token in ("special topics", "contemporary", "emerging")):
        score += 0.23
    if level <= 2:
        score += 0.08
    if level >= 4:
        score -= 0.05

    return max(0.05, min(0.95, score))


def _clean_text(value: Any) -> str:
    return " ".join(str(value or "").replace("\n", " ").split())


def _safe_int(value: Any) -> int | None:
    try:
        if value is None:
            return None
        parsed = int(float(value))
        return parsed if parsed >= 0 else None
    except (TypeError, ValueError):
        return None


def _safe_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _is_number(value: Any) -> bool:
    return _safe_float(value) is not None
