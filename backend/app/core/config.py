from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the recommendation service."""

    app_name: str = "Course Recommendation Service"
    app_version: str = "1.0.0"
    api_prefix: str = ""
    courses_path: Path = Path(__file__).resolve().parents[3] / "data" / "processed" / "courses.json"
    interactions_path: Path = (
        Path(__file__).resolve().parents[3] / "data" / "processed" / "user_interactions.json"
    )
    cache_ttl_seconds: int = 300
    cache_max_entries: int = 512
    # Abuse limits for the like/dismiss store (there is no authentication in this demo API).
    max_events_per_user: int = 500
    max_tracked_users: int = 10_000
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    model_config = SettingsConfigDict(
        env_prefix="COURSE_REC_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
