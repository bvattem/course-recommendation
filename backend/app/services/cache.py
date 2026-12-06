from __future__ import annotations

import threading
import time
from typing import Generic, TypeVar

T = TypeVar("T")


class TTLCache(Generic[T]):
    """Small in-memory TTL cache for hot recommendation requests."""

    def __init__(self, ttl_seconds: int = 300, max_entries: int = 512) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._lock = threading.Lock()
        self._store: dict[str, tuple[float, T]] = {}

    def get(self, key: str) -> T | None:
        now = time.time()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None

            expires_at, value = entry
            if expires_at < now:
                self._store.pop(key, None)
                return None

            return value

    def set(self, key: str, value: T) -> None:
        now = time.time()
        with self._lock:
            self._evict_expired_locked(now)
            if len(self._store) >= self._max_entries:
                oldest_key = min(self._store.items(), key=lambda item: item[1][0])[0]
                self._store.pop(oldest_key, None)

            self._store[key] = (now + self._ttl_seconds, value)

    def _evict_expired_locked(self, now: float) -> None:
        expired_keys = [key for key, (expires_at, _) in self._store.items() if expires_at < now]
        for key in expired_keys:
            self._store.pop(key, None)
