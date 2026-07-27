# HireMate AI

HireMate AI is an asynchronous Telegram bot that compares uploaded resume PDFs with a Job Description using Google Gemini.

## Requirements

- Python 3.12
- A Telegram bot token from BotFather
- A Gemini API key for `/analyze`

## Setup

1. Open a terminal in this directory.
2. Create and activate a virtual environment:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

4. Copy `.env.example` to `.env`, then set `BOT_TOKEN` and `GEMINI_API_KEY`.
5. Start the bot:

   ```powershell
   python bot.py
   ```

## Commands

- `/start` — welcome message and session initialization
- `/help` — workflow instructions
- `/reset` — clear the current chat's in-memory session
- `/analyze` — generate ATS reports and an overall candidate ranking

## Input behavior

- PDF uploads are recorded as resumes by default.
- To record a Job Description PDF, include `JD`, `JobDescription`, or `job_description` in its filename.
- Plain text messages are stored as the Job Description.

## Notes

Session data is stored only in process memory using `sessions[chat_id]`. It is lost when the bot restarts. No database, web framework, Docker setup, LangChain, or MCP is used.
