"""Telegram channel — platform adapter via long polling."""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownParameterType=false, reportUnknownArgumentType=false
# pyright: reportMissingTypeArgument=false, reportUnnecessaryComparison=false
# pyright: reportUnknownLambdaType=false

from __future__ import annotations

import asyncio
import contextlib
import os
from collections.abc import AsyncGenerator
from typing import TYPE_CHECKING

from loguru import logger
from telegram import BotCommand, Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler

from kimi_cli.config import TelegramChannelConfig

if TYPE_CHECKING:
    from kimi_cli.channels.runner import ChannelRunner
    from kimi_cli.channels.telegram.inbox import TelegramInbox


def _classify_error(error: Exception) -> str:
    """Map an exception to a user-facing error message."""
    msg = str(error)
    if "Maximum worker limit" in msg:
        return "System is busy, please try again later."
    if "timed out" in msg.lower() or "timeout" in msg.lower():
        return "Request timed out, you can retry."
    return "An internal error occurred, please re-send your message."


def _split_text(text: str, *, max_len: int = 4000) -> list[str]:
    """Split text into chunks, preferring newline boundaries."""
    if len(text) <= max_len:
        return [text]

    chunks: list[str] = []
    while text:
        if len(text) <= max_len:
            chunks.append(text)
            break
        cut = text.rfind("\n", 0, max_len)
        if cut <= 0:
            cut = max_len
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")
    return chunks


_BOT_COMMANDS: list[BotCommand] = [
    BotCommand(command="start", description="Start bot"),
    BotCommand(command="help", description="Show command hints"),
    BotCommand(command="reset", description="Reset current tape"),
    BotCommand(command="handoff", description="Create a new handoff anchor"),
    BotCommand(command="init", description="Generate AGENTS.md"),
    BotCommand(command="yolo", description="Toggle auto-approve mode"),
]


class TelegramChannel:
    """Telegram channel implementation using python-telegram-bot."""

    name = "telegram"

    def __init__(
        self, inbox: TelegramInbox, config: TelegramChannelConfig, runner: ChannelRunner
    ) -> None:
        self._inbox = inbox
        self._config = config
        self._runner = runner
        self._app: Application | None = None
        self._typing_tasks: dict[str, asyncio.Task[None]] = {}

    async def start(self) -> None:
        """Start the telegram bot application."""
        await self._runner.start()

        token = self._config.token.get_secret_value()
        if not token:
            token = os.environ.get("KIMI_TELEGRAM_TOKEN", "")
        if not token:
            raise RuntimeError(
                "No Telegram token configured: "
                "set channels.telegram.token in config or KIMI_TELEGRAM_TOKEN env var"
            )

        logger.info(
            "channel.telegram.start chats={} users={}",
            self._config.allow_chats or "all",
            self._config.allow_from or "all",
        )

        builder = Application.builder().token(token)
        self._app = builder.build()

        self._app.add_handler(CommandHandler("start", self._on_start))
        self._app.add_handler(CommandHandler("help", self._on_help))
        self._app.add_handler(MessageHandler(self._inbox.filter, self._on_message, block=False))

        await self._app.initialize()
        await self._app.start()
        await self._app.bot.set_my_commands(_BOT_COMMANDS)

        updater = self._app.updater
        if updater is None:
            return

        await updater.start_polling(drop_pending_updates=True, allowed_updates=["message"])
        logger.info("channel.telegram.polling")

        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            pass
        finally:
            with contextlib.suppress(Exception):
                if updater is not None and updater.running:
                    await updater.stop()
                await self._app.stop()
                await self._app.shutdown()
            self._app = None
            logger.info("channel.telegram.stopped")

    async def stop(self) -> None:
        """Stop the runner (bot cleanup is handled by cancelling start)."""
        await self._runner.stop()

    async def send(self, session_key: str, text: str) -> None:
        """Send a message back to the session_key (chat_id)."""
        if not self._app:
            return

        logger.info(
            "channel.telegram.send session_key={} text={}",
            session_key,
            text[:200],
        )

        _, chat_id = session_key.split("--", 1)
        chunks = _split_text(text, max_len=4000)

        for chunk in chunks:
            await self._send_with_retry(chat_id, chunk)

    async def send_error(self, session_key: str, error: str) -> None:
        """Send an error message."""
        await self.send(session_key, f"Error: {error}")

    async def _send_with_retry(self, chat_id: str, text: str) -> None:
        """Send a message with finite retries for resilience."""
        retries = [0.5, 1.0, 2.0]
        for attempt, delay in enumerate(retries + [0]):
            try:
                assert self._app is not None
                await self._app.bot.send_message(chat_id=int(chat_id), text=text)
                return
            except Exception as e:
                if attempt == len(retries):
                    logger.error(
                        "channel.telegram.send_fail chat_id={} error={}",
                        chat_id,
                        e,
                    )
                    break
                logger.warning(
                    "channel.telegram.send_retry chat_id={} attempt={} delay={} error={}",
                    chat_id,
                    attempt + 1,
                    delay,
                    e,
                )
                await asyncio.sleep(delay)

    async def _on_start(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /start command."""
        if update.message is None:
            return

        if not self._inbox.check_access(str(update.message.chat_id)):
            await update.message.reply_text("Access denied. Chat not allowed.")
            return

        await update.message.reply_text(
            "Kimi Telegram Channel is online.\n"
            "Type /help to see command hints.\n"
            "Send text to start."
        )

    async def _on_help(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /help command."""
        if update.message is None:
            return

        if not self._inbox.check_access(str(update.message.chat_id)):
            return

        await update.message.reply_text(
            "Common commands:\n"
            "/reset - Reset current tape\n"
            "/handoff - Create a new anchor boundary\n"
            "/init - Analyze codebase and generate AGENTS.md\n"
            "/yolo - Toggle auto-approve mode\n"
            "Tip: in groups, you can use /reset@botname format."
        )

    async def _on_message(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle incoming allowed messages."""
        if update.message is None:
            return

        chat_id = str(update.message.chat_id)

        async with self._start_typing(chat_id):
            try:
                result = await self._inbox.receive(update)
                if result is None:
                    return
                parsed, response = result
                if response:
                    await self.send(parsed.session_key, response)
            except Exception as e:
                session_key = f"telegram--{chat_id}"
                logger.warning(
                    "channel.telegram.prompt_error session_key={} error={}",
                    session_key,
                    e,
                )
                await self.send_error(session_key, _classify_error(e))

    @contextlib.asynccontextmanager
    async def _start_typing(self, chat_id: str) -> AsyncGenerator[None]:
        """Context manager to show typing indicator while processing."""
        typing_task = asyncio.create_task(self._typing_loop(chat_id))
        self._typing_tasks[chat_id] = typing_task
        try:
            yield
        finally:
            typing_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await typing_task
            self._typing_tasks.pop(chat_id, None)

    async def _typing_loop(self, chat_id: str) -> None:
        """Continuously show typing indicator every 4 seconds."""
        try:
            while self._app is not None:
                await self._app.bot.send_chat_action(chat_id=int(chat_id), action="typing")
                await asyncio.sleep(4.0)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.debug("channel.telegram.typing_error chat_id={} error={}", chat_id, e)
