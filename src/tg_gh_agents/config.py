"""Configuration loader for Telegram + GitHub Daily AI Agents."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_dotenv(dotenv_path: str | Path = ".env") -> None:
    """Load simple KEY=VALUE pairs from a .env file into os.environ if unset."""
    path = Path(dotenv_path)
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass(frozen=True)
class AgentConfig:
    """Runtime credentials and agent preferences."""

    telegram_bot_token: str
    telegram_chat_id: str
    github_token: str
    github_archive_repo: str
    weather_city: str
    timezone_offset_hours: int
    llm_provider: str
    gemini_api_key: str
    gemini_model: str
    openai_api_key: str
    openai_base_url: str
    openai_model: str

    @classmethod
    def from_env(cls, dotenv_path: str | Path = ".env") -> "AgentConfig":
        """Build configuration from environment variables and optional .env file."""
        load_dotenv(dotenv_path)
        gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        openai_key = os.getenv("OPENAI_API_KEY", "").strip()
        default_provider = "gemini" if gemini_key else ("openai" if openai_key else "heuristic")
        tz_raw = os.getenv("TIMEZONE_OFFSET_HOURS", "9").strip()
        try:
            tz_offset = int(tz_raw)
        except ValueError:
            tz_offset = 9

        return cls(
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
            github_token=os.getenv("GITHUB_TOKEN", "").strip(),
            github_archive_repo=os.getenv("GITHUB_ARCHIVE_REPO", os.getenv("GITHUB_DEFAULT_REPO", "")).strip(),
            weather_city=os.getenv("WEATHER_CITY", "Seoul").strip() or "Seoul",
            timezone_offset_hours=tz_offset,
            llm_provider=os.getenv("LLM_PROVIDER", default_provider).strip().lower(),
            gemini_api_key=gemini_key,
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
            openai_api_key=openai_key,
            openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/"),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip(),
        )

    def require_telegram(self) -> None:
        if not self.telegram_bot_token:
            raise ValueError("TELEGRAM_BOT_TOKEN is required.")
