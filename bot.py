"""Application entry point for the HireMate AI Telegram bot."""

from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters

from config import ConfigurationError, load_settings
from handlers import (
    analyze,
    error_handler,
    help_command,
    receive_document,
    receive_jd_text,
    receive_unsupported_media,
    reset,
    start,
)


def configure_logging() -> None:
    """Configure concise, production-friendly console logging."""
    logging.basicConfig(
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        level=logging.INFO,
    )


def build_application(token: str, gemini_api_key: str = "") -> Application:
    """Build and register the Telegram application's handlers."""
    application = Application.builder().token(token).build()
    # Kept in application memory only; the key is loaded from .env by config.py.
    application.bot_data["gemini_api_key"] = gemini_api_key
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("reset", reset))
    application.add_handler(CommandHandler("analyze", analyze))
    application.add_handler(MessageHandler(filters.Document.ALL, receive_document))
    application.add_handler(MessageHandler(filters.PHOTO, receive_unsupported_media))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, receive_jd_text))
    application.add_error_handler(error_handler)
    return application


def main() -> None:
    """Load settings and run long polling until the process is stopped."""
    configure_logging()
    try:
        settings = load_settings()
    except ConfigurationError as exc:
        logging.getLogger(__name__).critical("Configuration error: %s", exc)
        raise SystemExit(1) from exc

    application = build_application(settings.bot_token, settings.gemini_api_key)
    logging.getLogger(__name__).info("HireMate AI bot is starting")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
