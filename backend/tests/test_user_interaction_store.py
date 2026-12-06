from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest

from app.services.user_interaction_store import StoreCapacityError, UserInteractionStore


def test_corrupted_interaction_file_does_not_break_store_boot() -> None:
    storage_path = Path("data/processed") / f"test_interactions_{uuid4().hex}.json"
    storage_path.write_text("{not-json", encoding="utf-8")

    try:
        store = UserInteractionStore(storage_path)
        assert store.get_history("student_corrupt") == []

        store.record_event("student_corrupt", "COMPSCI 2AI4", "like")

        persisted = json.loads(storage_path.read_text(encoding="utf-8"))
        assert persisted["version"] == 1
        assert "student_corrupt" in persisted["users"]
    finally:
        storage_path.unlink(missing_ok=True)


def test_store_caps_events_per_user_and_number_of_users(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(UserInteractionStore, "_persist_to_disk", lambda self: None)
    store = UserInteractionStore(
        Path("does_not_exist_interactions.json"),
        max_events_per_user=3,
        max_users=1,
    )

    codes = ["COMPSCI 1MD3", "COMPSCI 2ML3", "COMPSCI 2AI4", "COMPSCI 2DB3", "COMPSCI 3RL3"]
    for code in codes:
        store.record_event("capped_user", code, "like")

    history = store.get_history("capped_user")
    assert [event.course_code for event in history] == codes[-3:]

    with pytest.raises(StoreCapacityError):
        store.record_event("second_user", "COMPSCI 1MD3", "like")
