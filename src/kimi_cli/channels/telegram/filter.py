"""Telegram message filter — access control by allowlists."""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownParameterType=false, reportUnknownArgumentType=false
# pyright: reportMissingTypeArgument=false

from __future__ import annotations

from typing import ClassVar

from telegram import Message
from telegram.ext import filters

from kimi_cli.channels.telegram.parse import has_content
from kimi_cli.config import TelegramChannelConfig


class TelegramMessageFilter(filters.MessageFilter):
    """Filter messages by allowlists. Mention check is deferred to MessageAggregator."""

    GROUP_CHAT_TYPES: ClassVar[set[str]] = {"group", "supergroup"}

    def __init__(self, config: TelegramChannelConfig) -> None:
        super().__init__()
        self._config = config

    def filter(self, message: Message) -> bool:
        if not has_content(message):
            return False

        chat_id = str(message.chat_id)
        if self._config.allow_chats and chat_id not in self._config.allow_chats:
            return False

        if self._config.allow_from and message.from_user:
            user_tokens = {str(message.from_user.id)}
            if message.from_user.username:
                user_tokens.add(message.from_user.username)
            if user_tokens.isdisjoint(self._config.allow_from):
                return False

        if message.chat.type == "private":
            return True

        # Group chat: always accept (MessageAggregator handles mention semantics).
        return message.chat.type in self.GROUP_CHAT_TYPES
