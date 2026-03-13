from __future__ import annotations

from pathlib import Path

import pytest
from kosong.message import Message

from kimi_cli.wire.types import TextPart
from tests.tape_helpers import make_test_context


@pytest.mark.asyncio
async def test_restore_bootstraps_empty_tape(tmp_path: Path) -> None:
    ctx = make_test_context(tmp_path)

    restored = await ctx.restore()

    assert restored is False
    assert ctx.history == []
    assert ctx.file_backend.exists()
    info = await ctx.info()
    assert info.anchors == 1
    assert info.last_anchor == "session/start"


@pytest.mark.asyncio
async def test_append_message_round_trips_across_context_instances(tmp_path: Path) -> None:
    ctx1 = make_test_context(tmp_path)
    await ctx1.restore()
    await ctx1.append_message(
        [
            Message(role="user", content=[TextPart(text="Hello")]),
            Message(role="assistant", content=[TextPart(text="Hi")]),
        ]
    )

    ctx2 = make_test_context(tmp_path)
    restored = await ctx2.restore()

    assert restored is True
    assert ctx2.history == [
        Message(role="user", content=[TextPart(text="Hello")]),
        Message(role="assistant", content=[TextPart(text="Hi")]),
    ]


@pytest.mark.asyncio
async def test_handoff_updates_last_anchor_and_keeps_tape_readable(tmp_path: Path) -> None:
    ctx = make_test_context(tmp_path)
    await ctx.restore()
    await ctx.append_message(Message(role="user", content=[TextPart(text="Need a handoff")]))

    entries = await ctx.handoff("session/research", state={"owner": "agent"})

    assert entries
    info = await ctx.info()
    assert info.last_anchor == "session/research"
    assert ctx.history == []


@pytest.mark.asyncio
async def test_reset_clears_messages_and_keeps_bootstrap_anchor(tmp_path: Path) -> None:
    ctx = make_test_context(tmp_path)
    await ctx.restore()
    await ctx.append_message(Message(role="user", content=[TextPart(text="Before reset")]))

    result = await ctx.reset()

    assert result == "ok"
    assert ctx.history == []
    info = await ctx.info()
    assert info.anchors == 1
    assert info.last_anchor == "session/start"


@pytest.mark.asyncio
async def test_search_finds_matching_messages(tmp_path: Path) -> None:
    ctx = make_test_context(tmp_path)
    await ctx.restore()
    await ctx.append_message(
        [
            Message(role="user", content=[TextPart(text="search needle")]),
            Message(role="assistant", content=[TextPart(text="different haystack")]),
        ]
    )

    results = await ctx.search("needle")

    assert results
    assert any("needle" in str(entry.payload).lower() for entry in results)


@pytest.mark.asyncio
async def test_file_backend_matches_tape_file_path(tmp_path: Path) -> None:
    ctx = make_test_context(tmp_path, tape_name="session-42")
    await ctx.restore()

    assert ctx.file_backend == tmp_path / "tapes" / "session-42.jsonl"
