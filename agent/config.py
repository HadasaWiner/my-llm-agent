"""Settings. Everything is read from the environment / a local .env file."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MAX_QUESTION_CHARS = 2000
MAX_TICKERS = 10
MAX_WRITE_ATTEMPTS = 2  # one draft + one correction, then show with a warning
MAX_CLARIFICATIONS = 2
NEWS_MAX_AGE_DAYS = 7


def app_dir() -> Path:
    """Folder of agent.exe when frozen, otherwise the repository root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def load_env() -> None:
    """Load .env from beside the exe / repo root, then from the current folder.

    Variables that are already set in the environment always win.
    """
    for path in (app_dir() / ".env", Path.cwd() / ".env"):
        if path.is_file():
            load_dotenv(path, encoding="utf-8-sig")


def _clean(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


@dataclass(frozen=True)
class Settings:
    api_key: str
    base_url: str
    model: str
    fallback_model: str
    news_source: str
    news_file: str
    reports_dir: Path
    tracing: bool
    debug: bool


def get_settings() -> Settings:
    load_env()
    wants_tracing = _clean("LANGSMITH_TRACING", "true").lower() in {"1", "true", "yes"}
    tracing = wants_tracing and bool(_clean("LANGSMITH_API_KEY"))
    # Without a key LangSmith would only print upload errors, so switch it off.
    os.environ["LANGSMITH_TRACING"] = "true" if tracing else "false"
    os.environ.setdefault("LANGSMITH_PROJECT", "stock-news-agent")
    return Settings(
        api_key=_clean("OPENROUTER_API_KEY"),
        base_url=_clean("OPENROUTER_BASE_URL", OPENROUTER_BASE_URL),
        model=_clean("OPENROUTER_MODEL", "openrouter/free"),
        fallback_model=_clean("OPENROUTER_FALLBACK_MODEL"),
        news_source=_clean("NEWS_SOURCE", "auto").lower(),
        news_file=_clean("NEWS_FILE"),
        reports_dir=Path(_clean("REPORTS_DIR", "reports")),
        tracing=tracing,
        debug=_clean("AGENT_DEBUG").lower() in {"1", "true", "yes"},
    )
