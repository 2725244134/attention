from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path
from uuid import UUID

import pytest
from kaos.path import KaosPath
from kosong.contrib.context.tape import TapeEntry
from kosong.message import Message

from kimi_cli.session import Session
from kimi_cli.web.api.sessions import truncate_tape_at_turn
from kimi_cli.web.store.sessions import invalidate_sessions_cache, load_session_by_id
from kimi_cli.wire.file import WireFileMetadata, WireMessageRecord
from kimi_cli.wire.protocol import WIRE_PROTOCOL_VERSION
from kimi_cli.wire.types import TextPart, TurnBegin, TurnEnd


@pytest.fixture
def isolated_share_dir(monkeypatch, tmp_path: Path) -> Path:
    share_dir = tmp_path / "share"
    share_dir.mkdir()

    def _get_share_dir() -> Path:
        share_dir.mkdir(parents=True, exist_ok=True)
        return share_dir

    monkeypatch.setattr("kimi_cli.share.get_share_dir", _get_share_dir)
    monkeypatch.setattr("kimi_cli.metadata.get_share_dir", _get_share_dir)
    monkeypatch.setattr("kimi_cli.tape.service.get_share_dir", _get_share_dir)
    return share_dir


@pytest.fixture
def work_dir(tmp_path: Path) -> KaosPath:
    path = tmp_path / "work"
    path.mkdir()
    return KaosPath.unsafe_from_local_path(path)


def _write_tape_entries(tape_path: Path, entries: list[TapeEntry]) -> None:
    tape_path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for index, entry in enumerate(entries, start=1):
        stored = TapeEntry(
            id=index,
            kind=entry.kind,
            payload=entry.payload,
            meta=entry.meta,
            date=entry.date,
        )
        lines.append(json.dumps(asdict(stored), ensure_ascii=False))
    tape_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_wire_turns(wire_path: Path, turns: list[str]) -> None:
    wire_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(WireFileMetadata(protocol_version=WIRE_PROTOCOL_VERSION).model_dump())]
    for turn in turns:
        begin = WireMessageRecord.from_wire_message(
            TurnBegin(user_input=[TextPart(text=turn)]),
            timestamp=time.time(),
        )
        end = WireMessageRecord.from_wire_message(
            TurnEnd(),
            timestamp=time.time(),
        )
        lines.append(json.dumps(begin.model_dump(mode="json")))
        lines.append(json.dumps(end.model_dump(mode="json")))
    wire_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def test_load_session_by_id_reads_tape_backed_session(
    isolated_share_dir: Path,
    work_dir: KaosPath,
) -> None:
    session = await Session.create(work_dir)
    _write_tape_entries(
        session.context_file,
        [
            TapeEntry.anchor("session/start", state={"owner": "human"}),
            TapeEntry.message(Message(role="user", content=[TextPart(text="hello from tape")])),
        ],
    )

    invalidate_sessions_cache()
    loaded = load_session_by_id(UUID(session.id))

    assert loaded is not None
    assert loaded.kimi_cli_session.context_file == session.context_file
    assert loaded.kimi_cli_session.tape_name == session.tape_name


def test_truncate_tape_at_turn_uses_user_message_boundaries(tmp_path: Path) -> None:
    tape_path = tmp_path / "history.jsonl"
    _write_tape_entries(
        tape_path,
        [
            TapeEntry.anchor("session/start", state={"owner": "human"}),
            TapeEntry.message(Message(role="user", content=[TextPart(text="turn one")])),
            TapeEntry.message(Message(role="assistant", content=[TextPart(text="answer one")])),
            TapeEntry.message(Message(role="user", content=[TextPart(text="turn two")])),
            TapeEntry.message(Message(role="assistant", content=[TextPart(text="answer two")])),
        ],
    )

    truncated = truncate_tape_at_turn(tape_path, 0)
    payloads = [json.loads(line)["payload"] for line in truncated]
    message_payloads = [payload for payload in payloads if isinstance(payload, dict) and "role" in payload]

    assert [payload.get("role") for payload in message_payloads] == [
        "user",
        "assistant",
    ]
    assert all(
        not (
            isinstance(payload, dict)
            and payload.get("role") == "user"
            and payload.get("content") == [{"type": "text", "text": "turn two"}]
        )
        for payload in payloads
    )


def test_truncate_tape_at_turn_counts_tape_mutating_slash_turns(tmp_path: Path) -> None:
    tape_path = tmp_path / "history.jsonl"
    wire_path = tmp_path / "wire.jsonl"
    _write_tape_entries(
        tape_path,
        [
            TapeEntry.anchor("session/start", state={"owner": "human"}),
            TapeEntry.event(
                "handoff",
                {
                    "name": "session/start",
                    "state": {"owner": "human"},
                },
            ),
            TapeEntry.message(Message(role="user", content=[TextPart(text="turn one")])),
            TapeEntry.message(Message(role="assistant", content=[TextPart(text="answer one")])),
            TapeEntry.event("run", {"status": "ok"}),
            TapeEntry.anchor("session/handoff", state={"summary": "phase one"}),
            TapeEntry.event(
                "handoff",
                {
                    "name": "session/handoff",
                    "state": {"summary": "phase one"},
                },
            ),
            TapeEntry.message(Message(role="user", content=[TextPart(text="turn two")])),
            TapeEntry.message(Message(role="assistant", content=[TextPart(text="answer two")])),
            TapeEntry.event("run", {"status": "ok"}),
        ],
    )
    _write_wire_turns(wire_path, ["turn one", "/handoff session/handoff phase one", "turn two"])

    before_handoff = truncate_tape_at_turn(tape_path, 0, wire_path=wire_path)
    before_handoff_payloads = [json.loads(line)["payload"] for line in before_handoff]
    assert {"name": "session/handoff", "state": {"summary": "phase one"}} not in before_handoff_payloads

    with_handoff = truncate_tape_at_turn(tape_path, 1, wire_path=wire_path)
    with_handoff_payloads = [json.loads(line)["payload"] for line in with_handoff]
    assert {"name": "session/handoff", "state": {"summary": "phase one"}} in with_handoff_payloads
    assert all(
        not (
            isinstance(payload, dict)
            and payload.get("role") == "user"
            and payload.get("content") == [{"type": "text", "text": "turn two"}]
        )
        for payload in with_handoff_payloads
    )


def test_truncate_tape_at_turn_ignores_read_only_slash_turns(tmp_path: Path) -> None:
    tape_path = tmp_path / "history.jsonl"
    wire_path = tmp_path / "wire.jsonl"
    _write_tape_entries(
        tape_path,
        [
            TapeEntry.anchor("session/start", state={"owner": "human"}),
            TapeEntry.event(
                "handoff",
                {
                    "name": "session/start",
                    "state": {"owner": "human"},
                },
            ),
            TapeEntry.message(Message(role="user", content=[TextPart(text="turn one")])),
            TapeEntry.message(Message(role="assistant", content=[TextPart(text="answer one")])),
            TapeEntry.event("run", {"status": "ok"}),
            TapeEntry.message(Message(role="user", content=[TextPart(text="turn two")])),
            TapeEntry.message(Message(role="assistant", content=[TextPart(text="answer two")])),
            TapeEntry.event("run", {"status": "ok"}),
        ],
    )
    _write_wire_turns(wire_path, ["turn one", "/tape:info", "turn two"])

    truncated = truncate_tape_at_turn(tape_path, 1, wire_path=wire_path)
    payloads = [json.loads(line)["payload"] for line in truncated]

    assert all(
        not (
            isinstance(payload, dict)
            and payload.get("role") == "user"
            and payload.get("content") == [{"type": "text", "text": "turn two"}]
        )
        for payload in payloads
    )
