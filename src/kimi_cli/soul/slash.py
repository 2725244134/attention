from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING

from kaos.path import KaosPath
from kosong.message import Message
from loguru import logger

import kimi_cli.prompts as prompts
from kimi_cli.soul import wire_send
from kimi_cli.soul.agent import load_agents_md
from kimi_cli.soul.context import Context
from kimi_cli.soul.message import system
from kimi_cli.tape.render import (
    render_tape_anchors,
    render_tape_info_list,
    render_tape_search,
)
from kimi_cli.utils.export import is_sensitive_file
from kimi_cli.utils.path import sanitize_cli_path, shorten_home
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

    del args
    temp_session_id = soul.context.tape_service.build_temp_session_id()
    temp_tape_name = soul.context.tape_service.session_tape_name(
        temp_session_id,
        Path(str(soul.runtime.session.work_dir)),
    )
    tmp_context = Context(
        tape_service=soul.context.tape_service,
        tape_name=temp_tape_name,
    )
    tmp_soul = KimiSoul(
        soul.agent,
        context=tmp_context,
        session_id=temp_session_id,
    )
    async with soul.context.tape_service.fork_tape(temp_tape_name, merge_back=False):
        await tmp_context.restore()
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
    del args
    if soul.runtime.approval.is_yolo():
        soul.runtime.approval.set_yolo(False)
        wire_send(TextPart(text="You only die once! Actions will require approval."))
    else:
        soul.runtime.approval.set_yolo(True)
        wire_send(TextPart(text="You only live once! All actions will be auto-approved."))


@registry.command
async def plan(soul: KimiSoul, args: str):
    """Toggle plan mode. Usage: /plan [on|off|view|clear]"""
    subcmd = args.strip().lower()

    if subcmd == "on":
        if not soul.plan_mode:
            await soul.toggle_plan_mode_from_manual()
        plan_path = soul.get_plan_file_path()
        wire_send(TextPart(text=f"Plan mode ON. Plan file: {plan_path}"))
        wire_send(StatusUpdate(plan_mode=soul.plan_mode))
        return

    if subcmd == "off":
        if soul.plan_mode:
            await soul.toggle_plan_mode_from_manual()
        wire_send(TextPart(text="Plan mode OFF. All tools are now available."))
        wire_send(StatusUpdate(plan_mode=soul.plan_mode))
        return

    if subcmd == "view":
        content = soul.read_current_plan()
        if content:
            wire_send(TextPart(text=content))
        else:
            wire_send(TextPart(text="No plan file found for this session."))
        return

    if subcmd == "clear":
        soul.clear_current_plan()
        wire_send(TextPart(text="Plan cleared."))
        return

    new_state = await soul.toggle_plan_mode_from_manual()
    if new_state:
        plan_path = soul.get_plan_file_path()
        wire_send(
            TextPart(
                text=f"Plan mode ON. Write your plan to: {plan_path}\n"
                "Use ExitPlanMode when done, or /plan off to exit manually."
            )
        )
    else:
        wire_send(TextPart(text="Plan mode OFF. All tools are now available."))
    wire_send(StatusUpdate(plan_mode=soul.plan_mode))


@registry.command(name="add-dir")
async def add_dir(soul: KimiSoul, args: str):
    """Add a directory to the workspace. Usage: /add-dir <path>. Run without args to list added dirs"""  # noqa: E501
    from kimi_cli.utils.path import is_within_directory, list_directory

    args = sanitize_cli_path(args)
    if not args:
        if not soul.runtime.additional_dirs:
            wire_send(TextPart(text="No additional directories. Usage: /add-dir <path>"))
        else:
            lines = ["Additional directories:"]
            for d in soul.runtime.additional_dirs:
                lines.append(f"  - {d}")
            wire_send(TextPart(text="\n".join(lines)))
        return

    path = KaosPath(args).expanduser().canonical()
    if not await path.exists():
        wire_send(TextPart(text=f"Directory does not exist: {path}"))
        return
    if not await path.is_dir():
        wire_send(TextPart(text=f"Not a directory: {path}"))
        return

    if path in soul.runtime.additional_dirs:
        wire_send(TextPart(text=f"Directory already in workspace: {path}"))
        return

    work_dir = soul.runtime.builtin_args.KIMI_WORK_DIR
    if is_within_directory(path, work_dir):
        wire_send(TextPart(text=f"Directory is already within the working directory: {path}"))
        return

    for existing in soul.runtime.additional_dirs:
        if is_within_directory(path, existing):
            wire_send(
                TextPart(
                    text=f"Directory is already within an added directory `{existing}`: {path}"
                )
            )
            return

    try:
        ls_output = await list_directory(path)
    except OSError as exc:
        wire_send(TextPart(text=f"Cannot read directory: {path} ({exc})"))
        return

    soul.runtime.additional_dirs.append(path)
    soul.runtime.session.state.additional_dirs.append(str(path))
    soul.runtime.session.save_state()

    system_message = system(
        f"The user has added an additional directory to the workspace: `{path}`\n\n"
        f"Directory listing:\n```\n{ls_output}\n```\n\n"
        "You can now read, write, search, and glob files in this directory "
        "as if it were part of the working directory."
    )
    await soul.context.append_message(Message(role="user", content=[system_message]))

    wire_send(TextPart(text=f"Added directory to workspace: {path}"))
    logger.info("Added additional directory: {path}", path=path)


@registry.command
async def export(soul: KimiSoul, args: str):
    """Export current session context to a markdown file"""
    from kimi_cli.utils.export import perform_export

    session = soul.runtime.session
    result = await perform_export(
        history=list(soul.context.history),
        session_id=session.id,
        work_dir=str(session.work_dir),
        token_count=soul.context.token_count,
        args=args,
        default_dir=Path(str(session.work_dir)),
    )
    if isinstance(result, str):
        wire_send(TextPart(text=result))
        return

    output, count = result
    display = shorten_home(KaosPath(str(output)))
    wire_send(TextPart(text=f"Exported {count} messages to {display}"))
    wire_send(
        TextPart(
            text="  Note: The exported file may contain sensitive information. "
            "Please be cautious when sharing it externally."
        )
    )


@registry.command(name="import")
async def import_context(soul: KimiSoul, args: str):
    """Import context from a file or session ID"""
    from kimi_cli.utils.export import perform_import

    target = sanitize_cli_path(args)
    if not target:
        wire_send(TextPart(text="Usage: /import <file_path or session_id>"))
        return

    session = soul.runtime.session
    raw_max_context_size = (
        soul.runtime.llm.max_context_size if soul.runtime.llm is not None else None
    )
    max_context_size = (
        raw_max_context_size
        if isinstance(raw_max_context_size, int) and raw_max_context_size > 0
        else None
    )
    result = await perform_import(
        target=target,
        current_session_id=session.id,
        work_dir=session.work_dir,
        context=soul.context,
        max_context_size=max_context_size,
    )
    if isinstance(result, str):
        wire_send(TextPart(text=result))
        return

    source_desc, content_len = result
    wire_send(TextPart(text=f"Imported context from {source_desc} ({content_len} chars)."))
    if source_desc.startswith("file") and is_sensitive_file(Path(target).name):
        wire_send(
            TextPart(
                text="Warning: This file may contain secrets (API keys, tokens, credentials). "
                "The content is now part of your session context."
            )
        )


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
