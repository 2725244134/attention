from __future__ import annotations

from pathlib import Path

from kosong.message import Message, TextPart

from kimi_cli.soul.context import Context
from kimi_cli.soul.denwarenji import DMail, denwa_renji
from kimi_cli.tape import FileTapeStore, TapeService
from kimi_cli.tools.tape import (
    TapeHandoff,
    TapeHandoffParams,
    TapeInfo,
    TapeInfoParams,
    TapeReset,
    TapeResetParams,
    TapeSearch,
    TapeSearchParams,
)


async def _make_context(tmp_path: Path) -> Context:
    context = Context(
        tape_service=TapeService(
            store=FileTapeStore(tmp_path / "tapes"),
            archive_dir=tmp_path / "tape-archives",
        ),
        tape_name="history",
    )
    await context.restore()
    return context


async def test_tape_info_requires_active_dmail(tmp_path: Path) -> None:
    await _make_context(tmp_path)
    result = await TapeInfo()(TapeInfoParams())
    assert result.is_error
    assert result.brief == "No active tape"


async def test_tape_tools_use_bound_active_tape(tmp_path: Path) -> None:
    context = await _make_context(tmp_path)
    await context.append_message(Message(role="user", content=[TextPart(text="alpha query")]))

    dmail = DMail(
        session_id="session-1",
        tape_name=context.tape_name,
        tape_service=context.tape_service,
        tape_context=context.tape_context,
        run_id="run-1",
        state={"session_id": "session-1"},
    )

    with denwa_renji.connect(dmail):
        info = await TapeInfo()(TapeInfoParams())
        search = await TapeSearch()(TapeSearchParams(query="alpha"))
        handoff = await TapeHandoff()(TapeHandoffParams(name="phase-1", summary="done"))
        reset = await TapeReset()(TapeResetParams(archive=False))

    assert not info.is_error
    assert "name: history" in str(info.output)
    assert not search.is_error
    assert "date:" in str(search.output)
    assert "data:" in str(search.output)
    assert "alpha query" in str(search.output)
    assert not handoff.is_error
    assert handoff.output == "anchor added: phase-1"
    assert not reset.is_error
    assert reset.output == "ok"

    refreshed = await context.info()
    assert refreshed.last_anchor == "session/start"
    assert refreshed.anchors == 1
    assert await context.search("alpha") == []
