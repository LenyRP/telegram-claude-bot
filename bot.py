#!/usr/bin/env python3
"""
Telegram bot that connects to your Claude Code environment.
Each Telegram user gets their own persistent Claude Code session.
"""

import os
import asyncio
import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from claude_agent_sdk import query, ClaudeAgentOptions, ResultMessage, SystemMessage

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
ALLOWED_USER_IDS = os.environ.get("ALLOWED_TELEGRAM_USER_IDS", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
WORK_DIR = os.environ.get("CLAUDE_WORK_DIR", "/home/coder/projects")

# Per-user session IDs for context continuity
user_sessions: dict[int, str] = {}

def is_allowed(user_id: int) -> bool:
    if not ALLOWED_USER_IDS:
        return True  # No allowlist set — open to anyone (not recommended)
    allowed = [uid.strip() for uid in ALLOWED_USER_IDS.split(",") if uid.strip()]
    return str(user_id) in allowed

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not is_allowed(user.id):
        await update.message.reply_text("Sorry, you are not authorized to use this bot.")
        return

    await update.message.reply_text(
        f"Hi {user.first_name}! I'm your Claude Code assistant.\n\n"
        "Send me any message and I'll run it as a Claude Code session with access to your files.\n\n"
        "Commands:\n"
        "/start — Show this message\n"
        "/reset — Start a fresh session"
    )

async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    if not is_allowed(user_id):
        await update.message.reply_text("Sorry, you are not authorized.")
        return

    if user_id in user_sessions:
        del user_sessions[user_id]

    await update.message.reply_text("Session reset. Your next message starts a fresh Claude Code session.")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    if not is_allowed(user_id):
        await update.message.reply_text("Sorry, you are not authorized.")
        return

    prompt = update.message.text
    if not prompt:
        return

    # Show typing indicator
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")

    # Build options — resume previous session if available
    options_kwargs = dict(
        cwd=WORK_DIR,
        allowed_tools=["Read", "Write", "Edit", "Bash", "Glob", "Grep", "WebSearch", "WebFetch"],
        permission_mode="acceptEdits",
        max_turns=20,
    )
    if user_id in user_sessions:
        options_kwargs["resume"] = user_sessions[user_id]

    options = ClaudeAgentOptions(**options_kwargs)

    result_text = ""
    try:
        async for message in query(prompt=prompt, options=options):
            if isinstance(message, SystemMessage) and message.subtype == "init":
                session_id = message.data.get("session_id")
                if session_id:
                    user_sessions[user_id] = session_id
            elif isinstance(message, ResultMessage):
                result_text = message.result or ""
    except Exception as e:
        logger.error(f"Error running Claude Code: {e}")
        await update.message.reply_text(f"Error: {e}")
        return

    if not result_text:
        result_text = "(No response)"

    # Telegram max message length is 4096 chars — split if needed
    for i in range(0, len(result_text), 4096):
        chunk = result_text[i:i+4096]
        await update.message.reply_text(chunk)

def main() -> None:
    if not TELEGRAM_TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN environment variable is not set.")
    if not ANTHROPIC_API_KEY:
        raise ValueError("ANTHROPIC_API_KEY environment variable is not set.")

    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("reset", reset))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info(f"Bot starting. Work dir: {WORK_DIR}")
    logger.info(f"Allowed users: {ALLOWED_USER_IDS or 'ALL (no restriction)'}")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
