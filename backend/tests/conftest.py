from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings
from app.main import create_app
from app.services.user_interaction_store import UserInteractionStore


@pytest.fixture()
def api_client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    fixtures_dir = ROOT / "backend" / "tests" / "fixtures"
    courses_path = fixtures_dir / "courses.sample.json"
    interactions_path = fixtures_dir / "interactions.empty.json"

    original_courses_path = settings.courses_path
    original_interactions_path = settings.interactions_path
    original_cache_ttl = settings.cache_ttl_seconds
    original_cache_max_entries = settings.cache_max_entries
    original_persist = UserInteractionStore._persist_to_disk

    settings.courses_path = courses_path
    settings.interactions_path = interactions_path
    settings.cache_ttl_seconds = 120
    settings.cache_max_entries = 256
    monkeypatch.setattr(UserInteractionStore, "_persist_to_disk", lambda self: None)

    app = create_app()
    with TestClient(app) as client:
        yield client

    settings.courses_path = original_courses_path
    settings.interactions_path = original_interactions_path
    settings.cache_ttl_seconds = original_cache_ttl
    settings.cache_max_entries = original_cache_max_entries
    UserInteractionStore._persist_to_disk = original_persist
