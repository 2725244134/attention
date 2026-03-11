from __future__ import annotations

import json
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING

from kosong.message import Message
from loguru import logger

import kimi_cli.prompts as prompts
from kimi_cli.soul import wire_send
from kimi_cli.soul.agent import load_agents_md
from kimi_cli.soul.context import Context
from kimi_cli.soul.message import system
from kimi_cli.tape import FileTapeStore, TapeService
from kimi_cli.tape.render import (
    render_tape_anchors,
    render_tape_info_list,
    render_tape_search,
)
from kimi_cli.utils.slashcmd import SlashCommandRegistry
from kimi_cli.wire.types import StatusUpdate, TextPart

if TYPE_CHECKING:
    from kimi_cli.soul.kimisoul import KimiSoul

type SoulSlashCmdFunc = Callable[[KimiSoul, str], None | Awaitable[None]]
"""
A function that runs as a KimiSoul-level slash command.

Raises:
    Any exception that can be raised by `Soul.run`.
"""

registry = SlashCommandRegistry[SoulSlashCmdFunc]()


@registry.command
async def init(soul: KimiSoul, args: str):
    """Analyze the codebase and generate an `AGENTS.md` file"""
    from kimi_cli.soul.kimisoul import KimiSoul

    with tempfile.TemporaryDirectory() as temp_dir:
        # `/init` runs in a disposable tape instead of forking the active one.
        # Merge-back and inherited subagent tape semantics belong to
        # `add-tape-fork-isolation`, not to this migration.
        tmp_tape_service = TapeService(
            store=FileTapeStore(Path(temp_dir) / "tapes"),
            archive_dir=Path(temp_dir) / "tape-archives",
        )
        tmp_context = Context(tape_service=tmp_tape_service, tape_name="init")
        await tmp_context.restore()
        tmp_soul = KimiSoul(soul.agent, context=tmp_context)
        await tmp_soul.run(prompts.INIT)

    agents_md = await load_agents_md(soul.runtime.builtin_args.KIMI_WORK_DIR)
    system_message = system(
        "The user just ran `/init` slash command. "
        "The system has analyzed the codebase and generated an `AGENTS.md` file. "
        f"Latest AGENTS.md file content:\n{agents_md}"
    )
    await soul.context.append_message(Message(role="user", content=[system_message]))


@registry.command
async def reset(soul: KimiSoul, args: str):
    """Reset the active tape"""
    archive = args.strip() == "--archive"
    logger.info("Running `/reset`, archive={archive}", archive=archive)
    result = await soul.context.reset(archive=archive)
    wire_send(TextPart(text=f"Active tape has been reset. {result}"))
    wire_send(StatusUpdate(context_usage=soul.status.context_usage))


@registry.command
async def handoff(soul: KimiSoul, args: str):
    """Append a new handoff anchor to the active tape"""
    name, state = _parse_handoff_args(args)
    logger.info("Running `/handoff` with name={name}", name=name)
    await soul.context.handoff(name, state=state)
    wire_send(TextPart(text=f"Created handoff anchor `{name}`."))
    wire_send(StatusUpdate(context_usage=soul.status.context_usage))


@registry.command(name="tape:info")
async def tape_info(soul: KimiSoul, args: str):
    """Show active tape information"""
    info = await soul.context.info()
    wire_send(TextPart(text=render_tape_info_list(info)))


@registry.command(name="tape:anchors")
async def tape_anchors(soul: KimiSoul, args: str):
    """List visible anchors from the active tape"""
    anchors = await soul.context.anchors()
    wire_send(TextPart(text=render_tape_anchors(anchors)))


@registry.command(name="tape:search")
async def tape_search(soul: KimiSoul, args: str):
    """Search the active tape"""
    query = args.strip()
    if not query:
        wire_send(TextPart(text="Usage: /tape:search <query>"))
        return

    entries = await soul.context.search(query)
    wire_send(TextPart(text=render_tape_search(entries)))


@registry.command
async def yolo(soul: KimiSoul, args: str):
    """Toggle YOLO mode (auto-approve all actions)"""
    if soul.runtime.approval.is_yolo():
        soul.runtime.approval.set_yolo(False)
        wire_send(TextPart(text="You only die once! Actions will require approval."))
    else:
        soul.runtime.approval.set_yolo(True)
        wire_send(TextPart(text="You only live once! All actions will be auto-approved."))


def _parse_handoff_args(args: str) -> tuple[str, dict[str, object] | None]:
    text = args.strip()
    if not text:
        return "handoff", None

    if text.startswith("{"):
        loaded = json.loads(text)
        if not isinstance(loaded, dict):
            raise ValueError("Handoff state must be a JSON object.")
        return "handoff", loaded

    parts = text.split(maxsplit=1)
    name = parts[0]
    if len(parts) == 1:
        return name, None

    rest = parts[1].strip()
    if rest.startswith("{"):
        loaded = json.loads(rest)
        if not isinstance(loaded, dict):
            raise ValueError("Handoff state must be a JSON object.")
        return name, loaded
    return name, {"summary": rest}
