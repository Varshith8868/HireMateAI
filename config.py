"""Application configuration loaded from the local environment."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


class ConfigurationError(RuntimeError):
    """Raised when required application configuration is missing."""


@dataclass(frozen=True, slots=True)
class Settings:
    """Runtime settings required by the bot."""

    bot_token: str
    gemini_api_key: str


def load_settings() -> Settings:
    """Load and validate environment variables from a .env file if present."""
    load_dotenv()

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()

    missing = [
        name
        for name, value in (("BOT_TOKEN", bot_token), ("GEMINI_API_KEY", gemini_api_key))
        if not value
    ]
    if missing:
        raise ConfigurationError(
            "Missing required environment variable(s): " + ", ".join(missing)
        )

    return Settings(bot_token=bot_token, gemini_api_key=gemini_api_key)
