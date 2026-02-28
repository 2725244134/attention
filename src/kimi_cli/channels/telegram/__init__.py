"""Telegram channel adapter."""

from __future__ import annotations

from typing import TYPE_CHECKING

from kimi_cli.channels.telegram.channel import TelegramChannel

if TYPE_CHECKING:
    from kimi_cli.channels.runner import ChannelRunner
    from kimi_cli.config import TelegramChannelConfig

__all__ = ["TelegramChannel", "create"]


def create(config: TelegramChannelConfig, runner: ChannelRunner) -> TelegramChannel:
    """Factory for the Telegram channel."""
    from kimi_cli.channels.telegram.inbox import TelegramInbox

    inbox = TelegramInbox(runner, config)
    return TelegramChannel(inbox, config, runner)
