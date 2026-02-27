"""Channel server entry point."""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import sys

from loguru import logger

from kimi_cli.channels.base import Channel
from kimi_cli.channels.runner import ChannelRunner


def _build_channels() -> list[Channel]:
    """Instantiate enabled channels."""
    from kimi_cli.config import load_config

    channels: list[Channel] = []
    for name, cfg in load_config().channels.enabled():
        runner = ChannelRunner()
        mod = importlib.import_module(f"kimi_cli.channels.{name}")
        channels.append(mod.create(cfg, runner))

    if not channels:
        raise RuntimeError("No channels enabled. Check your config.")

    return channels


async def _run_channels() -> None:
    """Start all enabled channels and run until cancelled."""
    channels = _build_channels()
    logger.info(
        "channel.server.start channels={}",
        sorted(ch.name for ch in channels),
    )

    tasks = [asyncio.create_task(_run_one(ch)) for ch in channels]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await asyncio.gather(*tasks)
        for ch in channels:
            with contextlib.suppress(Exception):
                await ch.stop()
        logger.info("channel.server.stop")


async def _run_one(channel: Channel) -> None:
    """Run a single channel with error logging."""
    try:
        await channel.start()
    except asyncio.CancelledError:
        raise
    except Exception as e:
        logger.error(
            "channel.server.channel_error channel={} error={}",
            channel.name,
            f"{e.__class__.__name__}: {e}",
        )


def run_channel_server(*, debug: bool = True) -> None:
    """Run the channel server.

    Top-level entry point for ``kimi channel``.
    """
    from kimi_cli.app import enable_logging

    enable_logging(debug, redirect_stderr=False)
    logger.add(sys.stderr, level="TRACE" if debug else "INFO")
    asyncio.run(_run_channels())
