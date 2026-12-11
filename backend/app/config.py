"""Process configuration for the workshop catalogue checkpoint."""

from dataclasses import dataclass
from os import environ
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_url: str
    seed_dir: Path
    secure_session_cookie: bool = False
    demo_profiles: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=environ.get("DATABASE_URL", "sqlite:///./data/afterclass.sqlite3"),
            seed_dir=Path(
                environ.get("WORKSHOP_SEED_DIR", Path(__file__).resolve().parents[2] / "data/seed/workshops")
            ),
            secure_session_cookie=environ.get("SECURE_SESSION_COOKIE") == "1",
            demo_profiles=environ.get("AFTERCLASS_DEMO_PROFILES") == "1",
        )
