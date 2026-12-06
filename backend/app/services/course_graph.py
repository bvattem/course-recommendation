from __future__ import annotations

from dataclasses import dataclass

from app.services.course_repository import CourseRecord


@dataclass(slots=True, frozen=True)
class GraphNode:
    code: str
    title: str


@dataclass(slots=True, frozen=True)
class CourseGraphResult:
    course: CourseRecord
    prerequisites: list[GraphNode]
    unlocks: list[GraphNode]
    total_unlocks: int


class CourseGraph:
    """Direct prerequisite / unlocked-course relationships built from the course catalog."""

    def __init__(self, courses: list[CourseRecord]) -> None:
        self._courses = {course.code: course for course in courses}
        # Some catalog codes carry suffixes ("BIOLOGY 3EP3 A/B S") that requirement text omits.
        self._base_code_index: dict[str, str] = {}
        for code in self._courses:
            self._base_code_index.setdefault(_base_code(code), code)

        self._prerequisites: dict[str, list[str]] = {}
        unlocks: dict[str, list[str]] = {}
        for course in courses:
            resolved = [
                code
                for code in dict.fromkeys(self._resolve(code) for code in course.prerequisites)
                if code and code != course.code
            ]
            self._prerequisites[course.code] = resolved
            for prerequisite in resolved:
                unlocks.setdefault(prerequisite, []).append(course.code)

        self._unlocks = {code: sorted(set(values)) for code, values in unlocks.items()}

    def resolve(self, course_code: str) -> str | None:
        return self._resolve(course_code)

    def get(self, course_code: str, unlock_limit: int = 12) -> CourseGraphResult | None:
        code = self._resolve(course_code)
        if code is None:
            return None

        unlock_codes = self._unlocks.get(code, [])
        return CourseGraphResult(
            course=self._courses[code],
            prerequisites=[self._node(item) for item in self._prerequisites.get(code, [])],
            unlocks=[self._node(item) for item in unlock_codes[:unlock_limit]],
            total_unlocks=len(unlock_codes),
        )

    def _resolve(self, course_code: str) -> str | None:
        normalized = " ".join(str(course_code or "").upper().split())
        if normalized in self._courses:
            return normalized
        return self._base_code_index.get(_base_code(normalized))

    def _node(self, code: str) -> GraphNode:
        return GraphNode(code=code, title=self._courses[code].title)


def _base_code(code: str) -> str:
    parts = code.split()
    return " ".join(parts[:2]) if len(parts) >= 2 else code
