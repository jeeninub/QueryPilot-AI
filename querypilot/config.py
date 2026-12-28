"""Settings, read from the environment (or a local .env file)."""

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO_DB = ROOT / "data" / "demo.db"


@dataclass(frozen=True)
class Settings:
    google_api_key: str | None
    model: str
    fallback_model: str | None  # asked when the main model is busy
    thinking: str | None  # low, medium or high; None means the model's default
    database_url: str | None  # None means the bundled SQLite demo database
    allowed_tables: tuple[str, ...]  # empty means every table in the database
    schema_tables: int  # databases with more tables than this get a schema search
    sample_values: int  # example values shown for each high-variety text column
    max_rows: int
    timeout_seconds: int


def load_settings() -> Settings:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    env = os.environ.get
    return Settings(
        google_api_key=env("GOOGLE_API_KEY") or None,
        model=env("QUERYPILOT_MODEL") or "gemini-3.5-flash-lite",
        fallback_model=env("QUERYPILOT_FALLBACK_MODEL") or "gemini-3.1-flash-lite",
        thinking=env("QUERYPILOT_THINKING") or None,
        database_url=env("DATABASE_URL") or None,
        allowed_tables=tuple(
            t.strip() for t in (env("ALLOWED_TABLES") or "").split(",") if t.strip()
        ),
        schema_tables=int(env("SCHEMA_TABLES") or 8),
        sample_values=int(env("SAMPLE_VALUES") or 3),
        max_rows=int(env("MAX_ROWS") or 200),
        timeout_seconds=int(env("QUERY_TIMEOUT_SECONDS") or 5),
    )
