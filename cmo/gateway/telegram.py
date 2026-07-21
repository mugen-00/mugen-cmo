from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters

from cmo.agent.core import Agent, Session
from cmo.config import Settings
from cmo.memory.store import MemoryStore

logger = logging.getLogger(__name__)

TELEGRAM_MSG_LIMIT = 4096


class TelegramGateway:
    def __init__(self, agent: Agent, settings: Settings, memory: MemoryStore | None = None):
        self.agent = agent
        self.settings = settings
        self.memory = memory
        self.sessions: dict[int, Session] = {}
        self.executor = ThreadPoolExecutor(max_workers=4)

    def _get_or_create_session(self, chat_id: int) -> Session:
        if chat_id not in self.sessions:
            if self.memory:
                info = self.memory.create_session("telegram", str(chat_id))
                session = Session(id=info.id, channel="telegram", user_id=str(chat_id))
            else:
                import uuid
                session = Session(id=str(uuid.uuid4()), channel="telegram", user_id=str(chat_id))
            self.sessions[chat_id] = session
        return self.sessions[chat_id]

    async def _handle_start(self, update: Update, context):
        await update.message.reply_text(
            "mugen-cmo online. Strategy, judgment, and briefs."
        )

    async def _handle_message(self, update: Update, context):
        if not update.message or not update.message.text:
            return

        chat_id = update.effective_chat.id
        user_text = update.message.text
        session = self._get_or_create_session(chat_id)

        # Send typing indicator
        await update.message.chat.send_action("typing")

        # Run agent in thread pool to avoid blocking
        import asyncio
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            self.executor,
            self.agent.handle_message,
            session,
            user_text,
        )

        # Split long messages
        for chunk in self._split_message(response):
            await update.message.reply_text(chunk)

    def _split_message(self, text: str) -> list[str]:
        if len(text) <= TELEGRAM_MSG_LIMIT:
            return [text]
        chunks = []
        while text:
            if len(text) <= TELEGRAM_MSG_LIMIT:
                chunks.append(text)
                break
            # Try to split at a newline
            split_at = text.rfind("\n", 0, TELEGRAM_MSG_LIMIT)
            if split_at == -1:
                split_at = TELEGRAM_MSG_LIMIT
            chunks.append(text[:split_at])
            text = text[split_at:].lstrip("\n")
        return chunks

    async def _handle_reset(self, update: Update, context):
        chat_id = update.effective_chat.id
        if chat_id in self.sessions:
            old = self.sessions.pop(chat_id)
            if self.memory:
                self.memory.end_session(
                    old.id,
                    summary=self.agent.summarize_session(old),
                    tool_count=old.tool_call_count,
                )
                self.agent.try_generate_skill(old)
        await update.message.reply_text("Session reset. Starting fresh!")

    def run(self):
        if not self.settings.telegram_bot_token:
            raise SystemExit("Error: TELEGRAM_BOT_TOKEN not set. Add it to .env")

        app = Application.builder().token(self.settings.telegram_bot_token).build()
        app.add_handler(CommandHandler("start", self._handle_start))
        app.add_handler(CommandHandler("reset", self._handle_reset))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_message))

        logger.info("Telegram bot starting...")
        print("Telegram bot running. Press Ctrl+C to stop.")
        app.run_polling()
