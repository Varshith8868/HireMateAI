"""Google Gemini integration for HireMate AI ATS analysis."""

from __future__ import annotations

import logging

from google import genai
from google.genai import types

MODEL = "gemini-3.6-flash"
logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """Raised when Gemini cannot complete an analysis request."""


def _log_gemini_exception(operation: str, error: Exception) -> None:
    """Write complete provider diagnostics to the terminal without exposing them to users."""
    logger.exception("Gemini %s failed", operation)
    logger.error("Gemini exception type: %s", type(error).__name__)
    logger.error("Gemini exception message: %s", error)


def _is_context_error(error: Exception) -> bool:
    """Identify Gemini responses caused by an input that is too large."""
    message = str(error).lower()
    return any(
        phrase in message
        for phrase in ("context length", "context window", "too many tokens", "input is too long")
    )


async def _create_response(client: genai.Client, instructions: str, input_text: str) -> str:
    """Generate text through the official asynchronous Google GenAI SDK client."""
    response = await client.aio.models.generate_content(
        model=MODEL,
        contents=input_text,
        config=types.GenerateContentConfig(system_instruction=instructions),
    )
    output = (response.text or "").strip()
    if not output:
        raise LLMError("Gemini returned an empty response.")
    return output


async def _summarize_text(client: genai.Client, text: str, label: str) -> str:
    """Reduce oversized content while retaining ATS-relevant information."""
    instructions = (
        "Summarize the supplied document for a later ATS comparison. Preserve names, "
        "skills, technologies, certifications, dates, roles, seniority, achievements, "
        "education, and projects. Return concise plain text only."
    )
    return await _create_response(client, instructions, f"{label}:\n{text}")


async def analyze_all_resumes(
    api_key: str, jd: str, resumes: list[dict[str, str]]
) -> str:
    """Analyze every uploaded resume in one Gemini request."""
    instructions = """You are an Expert ATS Recruiter, Senior Technical Hiring Manager,
Career Coach, and Resume Reviewer. Compare ALL uploaded resumes against the Job
Description together. Return beautiful, professional Telegram-friendly Markdown only.
Use emojis and readable headings. Do not use tables or code fences.

For EACH resume, include a separator and these sections:
Candidate Name; ATS Score (0-100); Recommendation (Excellent Match, Good Match,
Average Match, or Poor Match); Matching Skills; Missing Skills; Missing Technologies;
Missing Experience; Missing Certifications; Strong Sections; Weak Sections; Resume
Improvements; Projects to Build; Certifications to Earn; Learning Roadmap; Estimated ATS
Score after improvements; Reasoning.

Finally include a section titled "🏆 OVERALL RANKING" that ranks every candidate from
best to worst, explains why, and recommends who should be hired. Do not invent facts;
write "Not found" where information is absent."""
    resume_context = "\n\n".join(
        f"━━━━━━━━━━━━━━━━━━━━━━\nResume: {resume['filename']}\n\n{resume['text']}"
        for resume in resumes
    )
    input_text = (
        f"Job Description:\n{jd}\n\n"
        f"Uploaded Resumes:\n{resume_context}"
    )
    client = genai.Client(api_key=api_key)
    try:
        try:
            # This is intentionally the single Gemini request used by /analyze.
            return await _create_response(client, instructions, input_text)
        except Exception as exc:
            _log_gemini_exception("combined ATS analysis", exc)
            if _is_context_error(exc):
                raise LLMError("The uploaded session is too large for one ATS analysis.") from exc
            raise LLMError("Gemini could not analyze the uploaded resumes.") from exc
    finally:
        await client.aio.aclose()


async def analyze_resume(api_key: str, jd: str, resume: dict[str, str]) -> str:
    """Create an ATS report for one resume, with an oversized-input retry."""
    instructions = """You are an expert ATS recruiter and senior hiring manager.
Return Telegram-friendly Markdown only. Do not use tables or code fences.
Assess this one candidate against the supplied Job Description. Include exactly these sections:

📄 Resume: filename
👤 Candidate Name
🎯 ATS Score: integer/100
🏆 Recommendation: Excellent Match, Good Match, Average Match, or Poor Match
✅ Matching Skills
❌ Missing Skills
🧩 Missing Technologies
📜 Missing Certifications
💼 Missing Experience
💪 Strong Sections
⚠️ Weak Sections
💡 Suggested Resume Improvements
📂 Suggested Projects
🎓 Suggested Certifications
🛤️ Suggested Learning Path
📈 Estimated ATS Score After Improvements: integer/100
🔎 Why This Score Was Given

Use concise bullet points. Do not invent facts; state "Not found" where appropriate."""
    resume_text = resume["text"]
    input_text = (
        f"Job Description:\n{jd}\n\n"
        f"Resume filename: {resume['filename']}\n"
        f"Resume text:\n{resume_text}"
    )
    client = genai.Client(api_key=api_key)

    try:
        try:
            return await _create_response(client, instructions, input_text)
        except Exception as exc:
            _log_gemini_exception("resume analysis", exc)
            if not _is_context_error(exc):
                raise LLMError("Gemini could not analyze this resume.") from exc

            try:
                summary = await _summarize_text(client, resume_text, resume["filename"])
                retry_input = (
                    f"Job Description:\n{jd}\n\nResume filename: {resume['filename']}\n"
                    f"Condensed resume text:\n{summary}"
                )
                return await _create_response(client, instructions, retry_input)
            except Exception as retry_exc:
                _log_gemini_exception("resume analysis context retry", retry_exc)
                raise LLMError("This resume is too large for Gemini analysis.") from retry_exc
    finally:
        await client.aio.aclose()


async def rank_candidates(api_key: str, jd: str, reports: list[str]) -> str:
    """Compare completed resume reports and return an overall ranking."""
    instructions = """You are an expert ATS recruiter and senior hiring manager.
Return Telegram-friendly Markdown only. Do not use tables or code fences.
Create a final section titled "🏅 Overall Ranking". Rank all supplied candidate reports
from best to worst. Include Best Candidate, Second Best, and Third Best when available,
followed by short reasoning for every ranking. Do not invent candidates or facts."""
    input_text = f"Job Description:\n{jd}\n\nCandidate reports:\n\n" + "\n\n---\n\n".join(reports)
    client = genai.Client(api_key=api_key)

    try:
        try:
            return await _create_response(client, instructions, input_text)
        except Exception as exc:
            _log_gemini_exception("candidate ranking", exc)
            if not _is_context_error(exc):
                raise LLMError("Gemini could not rank the candidates.") from exc

            try:
                compact_reports = [
                    await _summarize_text(client, report, f"Candidate report {index}")
                    for index, report in enumerate(reports, start=1)
                ]
                compact_input = (
                    f"Job Description:\n{jd}\n\nCandidate reports:\n\n"
                    + "\n\n---\n\n".join(compact_reports)
                )
                return await _create_response(client, instructions, compact_input)
            except Exception as retry_exc:
                _log_gemini_exception("candidate ranking context retry", retry_exc)
                raise LLMError("The candidate reports are too large for Gemini to rank.") from retry_exc
    finally:
        await client.aio.aclose()


async def answer_recruitment_question(
    api_key: str,
    jd: str,
    resumes: list[dict[str, str]],
    analysis: str,
    question: str,
) -> str:
    """Answer a post-analysis user question using the complete session context."""
    instructions = """You are HireMate AI: an ATS Expert, Senior Recruiter, Technical
Interviewer, Career Coach, and Software Engineer Mentor. Answer professionally using
the uploaded resumes, Job Description, and ATS analysis whenever relevant. If the user
asks something unrelated to the uploaded files, answer normally. Do not claim facts not
present in the supplied context. Return concise, readable Telegram-friendly Markdown
with emojis when helpful. Do not use tables or code fences."""
    resume_context = "\n\n".join(
        f"Resume {index}: {resume['filename']}\n{resume['text']}"
        for index, resume in enumerate(resumes, start=1)
    )
    input_text = (
        f"Job Description:\n{jd}\n\n"
        f"Uploaded Resumes:\n{resume_context}\n\n"
        f"Previous ATS Analysis:\n{analysis}\n\n"
        f"User Question:\n{question}"
    )
    client = genai.Client(api_key=api_key)
    try:
        try:
            return await _create_response(client, instructions, input_text)
        except Exception as exc:
            _log_gemini_exception("recruitment conversation", exc)
            if _is_context_error(exc):
                raise LLMError("The session is too large to answer that question.") from exc
            raise LLMError("Gemini could not answer that question right now.") from exc
    finally:
        await client.aio.aclose()
