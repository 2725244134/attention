from __future__ import annotations

import asyncio
from pathlib import Path

from kaos.path import KaosPath
from kosong.message import Message
from kosong.tooling.empty import EmptyToolset

from kimi_cli.skill import Skill
from kimi_cli.skill.flow import Flow, FlowEdge, FlowNode
from kimi_cli.soul.agent import Agent, Runtime
from kimi_cli.soul.context import Context
from kimi_cli.soul.kimisoul import KimiSoul
from kimi_cli.tape import FileTapeStore, TapeService
from kimi_cli.wire.types import TextPart


def _make_flow() -> Flow:
    nodes = {
        "BEGIN": FlowNode(id="BEGIN", label="Begin", kind="begin"),
        "END": FlowNode(id="END", label="End", kind="end"),
    }
    outgoing = {
        "BEGIN": [FlowEdge(src="BEGIN", dst="END", label=None)],
        "END": [],
    }
    return Flow(nodes=nodes, outgoing=outgoing, begin_id="BEGIN", end_id="END")


def _make_soul(runtime: Runtime, tmp_path: Path) -> tuple[KimiSoul, Context]:
    agent = Agent(
        name="Test Agent",
        system_prompt="Test system prompt.",
        toolset=EmptyToolset(),
        runtime=runtime,
    )
    context = Context(
        tape_service=TapeService(
            store=FileTapeStore(tmp_path / "tapes"),
            archive_dir=tmp_path / "tape-archives",
        ),
        tape_name="history",
    )
    return KimiSoul(agent, context=context), context


def test_flow_skill_registers_skill_and_flow_commands(runtime: Runtime, tmp_path: Path) -> None:
    flow = _make_flow()
    skill_dir = tmp_path / "flow-skill"
    skill_dir.mkdir()
    flow_skill = Skill(
        name="flow-skill",
        description="Flow skill",
        type="flow",
        dir=KaosPath.unsafe_from_local_path(skill_dir),
        flow=flow,
    )
    runtime.skills = {"flow-skill": flow_skill}

    soul, _ = _make_soul(runtime, tmp_path)

    command_names = {cmd.name for cmd in soul.available_slash_commands}
    assert "skill:flow-skill" in command_names
    assert "flow:flow-skill" in command_names


def test_allowed_skill_filtering_hides_unlisted_commands(runtime: Runtime, tmp_path: Path) -> None:
    allowed_dir = tmp_path / "allowed-skill"
    allowed_dir.mkdir()
    blocked_dir = tmp_path / "blocked-skill"
    blocked_dir.mkdir()

    runtime.skills = {
        "allowed-skill": Skill(
            name="allowed-skill",
            description="Allowed",
            type="standard",
            dir=KaosPath.unsafe_from_local_path(allowed_dir),
        ),
        "blocked-skill": Skill(
            name="blocked-skill",
            description="Blocked",
            type="standard",
            dir=KaosPath.unsafe_from_local_path(blocked_dir),
        ),
    }

    soul, _ = _make_soul(runtime, tmp_path)
    filtered = KimiSoul(
        soul.agent,
        context=soul.context,
        runtime_state={"allowed_skills": ["allowed-skill"]},
    )

    command_names = {cmd.name for cmd in filtered.available_slash_commands}
    assert "skill:allowed-skill" in command_names
    assert "skill:blocked-skill" not in command_names


def test_removed_compaction_commands_do_not_register(runtime: Runtime, tmp_path: Path) -> None:
    soul, _ = _make_soul(runtime, tmp_path)
    command_names = set(soul._slash_command_map)
    assert "compact" not in command_names
    assert "clear" not in command_names


async def test_tape_slash_commands_persist_state(
    runtime: Runtime,
    tmp_path: Path,
    monkeypatch,
) -> None:
    soul, context = _make_soul(runtime, tmp_path)
    sent = []
    monkeypatch.setattr("kimi_cli.soul.slash.wire_send", sent.append)

    await context.restore()
    await context.append_message(Message(role="user", content=[TextPart(text="alpha query")]))

    commands = {cmd.name: cmd for cmd in soul.available_slash_commands}
    await commands["handoff"].func(soul, 'session/handoff {"summary":"hello"}')
    await commands["tape:info"].func(soul, "")
    await commands["tape:anchors"].func(soul, "")
    await commands["tape:search"].func(soul, "alpha")

    anchors = await context.anchors()
    info = await context.info()
    texts = [msg.text for msg in sent if isinstance(msg, TextPart)]

    assert anchors[-1].name == "session/handoff"
    assert anchors[-1].state == {"summary": "hello"}
    assert info.last_anchor == "session/handoff"
    assert any("Created handoff anchor `session/handoff`." in text for text in texts)
    assert any("- name: history" in text for text in texts)
    assert any(text.strip() == "- session/start\n- session/handoff" for text in texts)
    assert any("date:" in text and "data:" in text and "alpha query" in text for text in texts)


async def test_reset_slash_command_resets_active_tape(
    runtime: Runtime,
    tmp_path: Path,
    monkeypatch,
) -> None:
    soul, context = _make_soul(runtime, tmp_path)
    sent = []
    monkeypatch.setattr("kimi_cli.soul.slash.wire_send", sent.append)

    await context.restore()
    await context.append_message(Message(role="user", content=[TextPart(text="obsolete context")]))

    commands = {cmd.name: cmd for cmd in soul.available_slash_commands}
    await commands["reset"].func(soul, "")

    info = await context.info()
    search_results = await context.search("obsolete")
    texts = [msg.text for msg in sent if isinstance(msg, TextPart)]

    assert info.last_anchor == "session/start"
    assert info.anchors == 1
    assert search_results == []
    assert any("Active tape has been reset. ok" in text for text in texts)


async def test_init_slash_reuses_shared_tape_service_with_temp_session(
    runtime: Runtime,
    tmp_path: Path,
    monkeypatch,
) -> None:
    soul, context = _make_soul(runtime, tmp_path)

    async def _fake_run(self: KimiSoul, user_input):
        del self, user_input

    monkeypatch.setattr("kimi_cli.soul.kimisoul.KimiSoul.run", _fake_run)
    monkeypatch.setattr(
        "kimi_cli.soul.slash.load_agents_md",
        lambda work_dir: asyncio.sleep(0, result="Generated agents content"),
    )

    await context.restore()
    commands = {cmd.name: cmd for cmd in soul.available_slash_commands}
    await commands["init"].func(soul, "")

    tape_files = sorted((tmp_path / "tapes").glob("*.jsonl"))
    assert [file.name for file in tape_files] == [f"{context.tape_name}.jsonl"]
    assert any("Generated agents content" in message.extract_text("\n") for message in context.history)
