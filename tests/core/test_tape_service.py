from __future__ import annotations

from pathlib import Path

import pytest
from kosong.message import Message

from kimi_cli.tape import FileTapeStore, TapeService
from kimi_cli.wire.types import TextPart


def _message(role: str, text: str) -> Message:
    return Message(role=role, content=[TextPart(text=text)])


@pytest.mark.asyncio
async def test_tape_service_bootstrap_handoff_and_reset(tmp_path: Path) -> None:
    service = TapeService(
        store=FileTapeStore(tmp_path / "tapes"),
        archive_dir=tmp_path / "tape-archives",
    )

    await service.ensure_bootstrap_anchor("demo")
    await service.append_messages("demo", [_message("user", "hello world")])
    await service.handoff("demo", name="session/handoff", state={"summary": "keep this"})

    info = await service.info("demo")
    anchors = await service.anchors("demo")

    assert info.entries >= 4
    assert info.anchors == 2
    assert anchors[-1].name == "session/handoff"
    assert anchors[-1].state == {"summary": "keep this"}

    result = await service.reset("demo", archive=True)
    reset_info = await service.info("demo")
    reset_anchors = await service.anchors("demo")

    assert result.startswith("Archived: ")
    assert reset_info.anchors == 1
    assert len(reset_anchors) == 1
    assert reset_anchors[0].name == "session/start"
    assert reset_anchors[0].state["owner"] == "human"
    assert "archived" in reset_anchors[0].state


@pytest.mark.asyncio
async def test_file_tape_store_search_supports_substring_and_fuzzy(tmp_path: Path) -> None:
    service = TapeService(
        store=FileTapeStore(tmp_path / "tapes"),
        archive_dir=tmp_path / "tape-archives",
    )
    await service.ensure_bootstrap_anchor("demo")
    await service.append_messages(
        "demo",
        [
            _message("user", "apple pie recipe"),
            _message("assistant", "pear tart"),
        ],
    )

    substring_matches = await service.search(service.query_tape("demo").query("apple"))

    assert len(substring_matches) == 1
    assert substring_matches[0].kind == "message"
    assert Message.model_validate(substring_matches[0].payload).extract_text(" ") == "apple pie recipe"

    pytest.importorskip("rapidfuzz")
    fuzzy_matches = await service.search(service.query_tape("demo").query("appel recpe"))

    assert len(fuzzy_matches) == 1
    assert Message.model_validate(fuzzy_matches[0].payload).extract_text(" ") == "apple pie recipe"
