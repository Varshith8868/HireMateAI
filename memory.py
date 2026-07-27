"""Simple process-local session memory for HireMate AI."""

from __future__ import annotations

from typing import Any

# Intentional in-memory storage: sessions are cleared when the bot restarts.
sessions: dict[int, dict[str, Any]] = {}


def get_session(chat_id: int) -> dict[str, Any]:
    """Return an existing session or create a clean one for the chat."""
    return sessions.setdefault(
        chat_id,
        {"resumes": [], "jd": "", "analysis": "", "ready_for_analysis": False},
    )


def reset_session(chat_id: int) -> None:
    """Clear every item held for a chat."""
    sessions[chat_id] = {
        "resumes": [],
        "jd": "",
        "analysis": "",
        "ready_for_analysis": False,
    }
