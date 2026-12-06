from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from json import JSONDecodeError
from pathlib import Path
from threading import Lock
from typing import Literal

from app.models.schemas import UserHistoryEvent

PreferenceEventType = Literal["like", "dismiss"]
DEFAULT_USER_ID = "default_user"
DEFAULT_MAX_EVENTS_PER_USER = 500
DEFAULT_MAX_USERS = 10_000


class StoreCapacityError(RuntimeError):
    """Raised when a new user cannot be tracked because the store is full."""


def normalize_user_id(user_id: str | None) -> str:
    candidate = str(user_id or "").strip()
    return candidate or DEFAULT_USER_ID


def normalize_course_code(course_code: str) -> str:
    return str(course_code or "").upper().replace("\u00a0", " ").strip()


@dataclass(slots=True)
class StoredPreferenceEvent:
    course_code: str
    event_type: PreferenceEventType
    timestamp: datetime


class UserInteractionStore:
    """Stores user preference events in memory and persists them to disk as JSON."""

    def __init__(
        self,
        storage_path: Path,
        *,
        max_events_per_user: int = DEFAULT_MAX_EVENTS_PER_USER,
        max_users: int = DEFAULT_MAX_USERS,
    ) -> None:
        self._storage_path = storage_path
        self._max_events_per_user = max(1, max_events_per_user)
        self._max_users = max(1, max_users)
        self._events_by_user: dict[str, list[StoredPreferenceEvent]] = {}
        self._lock = Lock()
        self._load_from_disk()

    def record_event(
        self,
        user_id: str | None,
        course_code: str,
        event_type: PreferenceEventType,
    ) -> StoredPreferenceEvent:
        normalized_user_id = normalize_user_id(user_id)
        normalized_course_code = normalize_course_code(course_code)
        if not normalized_course_code:
            raise ValueError("course_code is required.")

        with self._lock:
            if (
                normalized_user_id not in self._events_by_user
                and len(self._events_by_user) >= self._max_users
            ):
                raise StoreCapacityError("Preference store is full; try again later.")
            existing_events = self._events_by_user.setdefault(normalized_user_id, [])
            for previous_event in reversed(existing_events):
                if previous_event.course_code != normalized_course_code:
                    continue
                if previous_event.event_type == event_type:
                    # Idempotent write: avoid duplicate like/dismiss events for the same state.
                    return previous_event
                break
            event = StoredPreferenceEvent(
                course_code=normalized_course_code,
                event_type=event_type,
                timestamp=datetime.now(UTC),
            )
            existing_events.append(event)
            if len(existing_events) > self._max_events_per_user:
                # Bound storage per user: drop the oldest events, keep the most recent ones.
                del existing_events[: len(existing_events) - self._max_events_per_user]
            self._persist_to_disk()

        return event

    def get_history(self, user_id: str | None) -> list[StoredPreferenceEvent]:
        normalized_user_id = normalize_user_id(user_id)
        with self._lock:
            return list(self._events_by_user.get(normalized_user_id, []))

    def get_active_user_history(self, user_id: str | None) -> list[UserHistoryEvent]:
        latest_by_course = self._latest_preference_by_course(user_id)
        return [
            UserHistoryEvent(course_code=course_code, event_type=event_type)
            for course_code, event_type in latest_by_course.items()
        ]

    def get_active_preference_sets(self, user_id: str | None) -> tuple[list[str], list[str]]:
        latest_by_course = self._latest_preference_by_course(user_id)
        liked = sorted(code for code, event in latest_by_course.items() if event == "like")
        dismissed = sorted(code for code, event in latest_by_course.items() if event == "dismiss")
        return liked, dismissed

    def _latest_preference_by_course(self, user_id: str | None) -> dict[str, PreferenceEventType]:
        events = self.get_history(user_id)
        latest_by_course: dict[str, PreferenceEventType] = {}
        for event in events:
            latest_by_course[event.course_code] = event.event_type
        return latest_by_course

    def _load_from_disk(self) -> None:
        if not self._storage_path.exists():
            return

        try:
            with self._storage_path.open("r", encoding="utf-8-sig") as handle:
                payload = json.load(handle)
        except (OSError, JSONDecodeError, UnicodeDecodeError):
            # Keep the service bootable even if the history file is corrupted.
            self._events_by_user = {}
            return

        if not isinstance(payload, dict):
            return

        raw_users = payload.get("users")
        if not isinstance(raw_users, dict):
            return

        restored: dict[str, list[StoredPreferenceEvent]] = {}
        for raw_user_id, raw_events in raw_users.items():
            if not isinstance(raw_events, list):
                continue

            user_id = normalize_user_id(raw_user_id)
            events: list[StoredPreferenceEvent] = []
            for item in raw_events:
                if not isinstance(item, dict):
                    continue

                course_code = normalize_course_code(item.get("course_code", ""))
                event_type = item.get("event_type")
                timestamp_raw = item.get("timestamp")
                if not course_code or event_type not in ("like", "dismiss"):
                    continue

                try:
                    timestamp = datetime.fromisoformat(str(timestamp_raw))
                except ValueError:
                    continue

                if timestamp.tzinfo is None:
                    timestamp = timestamp.replace(tzinfo=UTC)

                events.append(
                    StoredPreferenceEvent(
                        course_code=course_code,
                        event_type=event_type,
                        timestamp=timestamp,
                    )
                )

            if events:
                restored[user_id] = events[-self._max_events_per_user :]

        self._events_by_user = restored

    def _persist_to_disk(self) -> None:
        payload = {
            "version": 1,
            "users": {
                user_id: [
                    {
                        "course_code": event.course_code,
                        "event_type": event.event_type,
                        "timestamp": event.timestamp.isoformat(),
                    }
                    for event in events
                ]
                for user_id, events in self._events_by_user.items()
            },
        }

        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self._storage_path.with_suffix(f"{self._storage_path.suffix}.tmp")
        with temp_path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())

        # Replace is atomic on the same filesystem and avoids half-written JSON files.
        temp_path.replace(self._storage_path)
