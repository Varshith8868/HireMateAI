"""Telegram command and message handlers for HireMate AI."""

from __future__ import annotations

import logging
from io import BytesIO

from telegram import Update
from telegram.constants import ChatAction, ParseMode
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from llm import LLMError, analyze_all_resumes, answer_recruitment_question
from memory import get_session, reset_session
from parser import EmptyPDFError, EncryptedPDFError, InvalidPDFError, extract_pdf_text

logger = logging.getLogger(__name__)

WELCOME_MESSAGE = """Welcome to HireMate AI.

Upload one or more resume PDFs.

After uploading resumes, upload one Job Description PDF or send the JD as text.

Then type /analyze.

After analysis you can ask questions."""

HELP_MESSAGE = """How to use HireMate AI:

1. Upload one or more resume PDFs.
2. Upload one Job Description PDF (name it with JD, JobDescription, or job_description), or send the JD as text.
3. Type /analyze when you are ready.

/reset clears the current chat session.

ATS analysis is not enabled in this foundation build yet."""

TELEGRAM_MESSAGE_LIMIT = 4000


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Welcome a user and initialize their session."""
    if update.effective_chat is None or update.effective_message is None:
        return
    get_session(update.effective_chat.id)
    await update.effective_message.reply_text(WELCOME_MESSAGE)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Explain the upload and analysis workflow."""
    if update.effective_message is not None:
        await update.effective_message.reply_text(HELP_MESSAGE)


async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Clear all in-memory data associated with the current chat."""
    if update.effective_chat is None or update.effective_message is None:
        return
    reset_session(update.effective_chat.id)
    await update.effective_message.reply_text("Your HireMate AI session has been reset.")


def is_job_description_filename(filename: str) -> bool:
    """Return whether a filename follows the documented JD naming convention."""
    name = filename.lower()
    return any(
        marker in name
        for marker in (
            "jd",
            "job",
            "jobdescription",
            "job_description",
            "requirement",
            "requirements",
            "role",
            "position",
        )
    )


async def receive_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Validate, parse, and store an uploaded resume or Job Description PDF."""
    if update.effective_chat is None or update.effective_message is None:
        return

    document = update.effective_message.document
    if document is None:
        return
    if document.mime_type != "application/pdf":
        await update.effective_message.reply_text(
            "Thanks for the upload. HireMate AI accepts PDF files only; please send a resume or Job Description as a PDF."
        )
        return
    session = get_session(update.effective_chat.id)
    filename = document.file_name or "document.pdf"
    is_jd = is_job_description_filename(filename)

    try:
        telegram_file = await context.bot.get_file(document.file_id)
        buffer = BytesIO()
        await telegram_file.download_to_memory(out=buffer)
        text = extract_pdf_text(buffer.getvalue())
    except EncryptedPDFError as exc:
        await update.effective_message.reply_text(str(exc))
        return
    except EmptyPDFError as exc:
        await update.effective_message.reply_text(str(exc))
        return
    except InvalidPDFError as exc:
        await update.effective_message.reply_text(str(exc))
        return
    except Exception:
        logger.exception("Unable to download or parse PDF: %s", filename)
        await update.effective_message.reply_text(
            "I could not process that PDF. Please try a valid, readable PDF."
        )
        return

    if is_jd:
        # A newer JD always replaces the prior one for the current session.
        session["jd"] = text
        session["analysis"] = ""
        session["ready_for_analysis"] = bool(session["resumes"])
        await update.effective_message.reply_text(
            f"✅ Job Description received.\n\nResumes uploaded: {len(session['resumes'])}\n\nReady for /analyze"
        )
        return

    session["resumes"].append({"filename": filename, "text": text})
    session["analysis"] = ""
    session["ready_for_analysis"] = bool(session["jd"])
    await update.effective_message.reply_text(
        f"✅ Resume received.\n\nCurrent resumes uploaded: {len(session['resumes'])}\n\nWaiting for more resumes or a Job Description."
    )


async def receive_jd_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Store a JD before analysis, then route later text to the chat assistant."""
    if update.effective_chat is None or update.effective_message is None:
        return

    session = get_session(update.effective_chat.id)
    if session["analysis"]:
        await recruitment_chat(update, context, session)
        return

    if session["jd"]:
        await update.effective_message.reply_text(
            "A Job Description is already stored. Use /reset to start a new session."
        )
        return

    jd_text = (update.effective_message.text or "").strip()
    if not jd_text:
        await update.effective_message.reply_text("Please send a non-empty Job Description.")
        return

    session["jd"] = jd_text
    session["ready_for_analysis"] = bool(session["resumes"])
    await update.effective_message.reply_text(
        "✅ Job Description saved.\n\nNow upload resumes if needed.\n\nWhen ready type\n/analyze"
    )


async def recruitment_chat(
    update: Update, context: ContextTypes.DEFAULT_TYPE, session: dict
) -> None:
    """Answer a normal text message after ATS analysis using session context."""
    if update.effective_chat is None or update.effective_message is None:
        return
    if not session["resumes"] or not session["jd"]:
        await update.effective_message.reply_text(
            "Please upload resumes and a Job Description first."
        )
        return

    api_key = context.application.bot_data.get("gemini_api_key", "")
    if not isinstance(api_key, str) or not api_key:
        logger.error("Gemini API key is missing from the application configuration")
        await update.effective_message.reply_text(
            "AI conversation is temporarily unavailable because the Gemini API key is not configured."
        )
        return

    question = (update.effective_message.text or "").strip()
    if not question:
        return

    await update.effective_message.reply_text("💬 Thinking...")
    await update.effective_chat.send_action(ChatAction.TYPING)
    try:
        response = await answer_recruitment_question(
            api_key, session["jd"], session["resumes"], session["analysis"], question
        )
    except LLMError:
        logger.exception("Recruitment chat failed")
        await update.effective_message.reply_text(
            "I could not answer that question right now. Please try again shortly."
        )
        return

    await _send_markdown(update.effective_message, response)


async def receive_unsupported_media(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Politely decline image uploads, which Telegram sends outside Document.ALL."""
    if update.effective_message is not None:
        await update.effective_message.reply_text(
            "HireMate AI accepts resume and Job Description PDFs only; images are not supported."
        )


def _split_message(text: str) -> list[str]:
    """Split long analysis output at line boundaries for Telegram's message limit."""
    chunks: list[str] = []
    remaining = text.strip()
    while remaining:
        if len(remaining) <= TELEGRAM_MESSAGE_LIMIT:
            chunks.append(remaining)
            break
        split_at = remaining.rfind("\n", 0, TELEGRAM_MESSAGE_LIMIT)
        if split_at <= 0:
            split_at = TELEGRAM_MESSAGE_LIMIT
        chunks.append(remaining[:split_at])
        remaining = remaining[split_at:].lstrip()
    return chunks


async def _send_markdown(message, text: str) -> None:
    """Send AI text as Markdown and fall back to plain text if formatting is invalid."""
    for chunk in _split_message(text):
        try:
            await message.reply_text(chunk, parse_mode=ParseMode.MARKDOWN)
        except BadRequest:
            logger.warning("AI response contained invalid Telegram Markdown; using plain text")
            await message.reply_text(chunk)


async def analyze(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Run ATS analysis for all stored resumes and create a final ranking."""
    if update.effective_chat is None or update.effective_message is None:
        return

    session = get_session(update.effective_chat.id)
    if not session["resumes"]:
        await update.effective_message.reply_text(
            "Please upload at least one resume PDF before running /analyze."
        )
        return
    if not session["jd"]:
        await update.effective_message.reply_text(
            "Please upload a Job Description PDF or send the Job Description as text before running /analyze."
        )
        return

    api_key = context.application.bot_data.get("gemini_api_key", "")
    if not isinstance(api_key, str) or not api_key:
        logger.error("Gemini API key is missing from the application configuration")
        await update.effective_message.reply_text(
            "AI analysis is temporarily unavailable because the Gemini API key is not configured."
        )
        return

    await update.effective_message.reply_text("🔍 Reading resumes...")
    await update.effective_chat.send_action(ChatAction.TYPING)
    await update.effective_message.reply_text("🤖 Comparing with Job Description...")

    await update.effective_message.reply_text("📊 Calculating ATS Scores...")
    await update.effective_chat.send_action(ChatAction.TYPING)
    try:
        full_analysis = await analyze_all_resumes(api_key, session["jd"], session["resumes"])
    except LLMError:
        logger.exception("ATS analysis failed")
        await update.effective_message.reply_text(
            "I could not analyze the uploaded resumes right now. Please try again shortly."
        )
        return

    session["analysis"] = full_analysis
    await _send_markdown(update.effective_message, full_analysis)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Log unexpected handler errors without exposing internals to users."""
    logger.exception("Unhandled Telegram update error", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message is not None:
        try:
            await update.effective_message.reply_text(
                "Something went wrong while processing that request. Please try again."
            )
        except Exception:
            logger.exception("Unable to send an error response to the user")
