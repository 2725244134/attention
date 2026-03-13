from __future__ import annotations

import json
import os
import time
from dataclasses import asdict
from pathlib import Path

import pytest
from kaos.path import KaosPath
from kosong.contrib.context.tape import TapeEntry
from kosong.message import Message

from kimi_cli.session import Session, default_session_id
from kimi_cli.wire.file import WireFileMetadata, WireMessageRecord
from kimi_cli.wire.protocol import WIRE_PROTOCOL_VERSION
from kimi_cli.wire.types import TextPart, TurnBegin


@pytest.fixture
def isolated_share_dir(monkeypatch, tmp_path: Path) -> Path:
    """Provide an isolated share directory for metadata operations."""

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


def _write_wire_turn(session_dir: Path, text: str):
    wire_file = session_dir / "wire.jsonl"
    wire_file.parent.mkdir(parents=True, exist_ok=True)
    metadata = WireFileMetadata(protocol_version=WIRE_PROTOCOL_VERSION)
    record = WireMessageRecord.from_wire_message(
        TurnBegin(user_input=[TextPart(text=text)]),
        timestamp=time.time(),
    )
    with wire_file.open("w", encoding="utf-8") as f:
        f.write(json.dumps(metadata.model_dump(mode="json")) + "\n")
        f.write(json.dumps(record.model_dump(mode="json")) + "\n")


def _write_wire_metadata(session_dir: Path):
    wire_file = session_dir / "wire.jsonl"
    wire_file.parent.mkdir(parents=True, exist_ok=True)
    metadata = WireFileMetadata(protocol_version=WIRE_PROTOCOL_VERSION)
    wire_file.write_text(
        json.dumps(metadata.model_dump(mode="json")) + "\n",
        encoding="utf-8",
    )


def _write_context_message(context_file: Path, text: str):
    context_file.parent.mkdir(parents=True, exist_ok=True)
    message = Message(role="user", content=[TextPart(text=text)])
    entry = TapeEntry.message(message)
    stored = TapeEntry(
        id=1,
        kind=entry.kind,
        payload=entry.payload,
        meta=entry.meta,
        date=entry.date,
    )
    context_file.write_text(json.dumps(asdict(stored), ensure_ascii=False) + "\n", encoding="utf-8")


def _write_tape_entries(context_file: Path, entries: list[TapeEntry]):
    context_file.parent.mkdir(parents=True, exist_ok=True)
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
    context_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_context_records(context_file: Path, *records: dict[str, object]) -> None:
    context_file.parent.mkdir(parents=True, exist_ok=True)
    context_file.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )


async def test_create_sets_fallback_title(isolated_share_dir: Path, work_dir: KaosPath):
    session = await Session.create(work_dir)
    assert session.title.startswith("Untitled (")
    assert session.context_file.exists()


async def test_find_uses_wire_title(isolated_share_dir: Path, work_dir: KaosPath):
    session = await Session.create(work_dir)
    _write_wire_turn(session.dir, "hello world from wire file")

    found = await Session.find(work_dir, session.id)
    assert found is not None
    assert found.title.startswith("hello world from wire file")


async def test_list_sorts_by_updated_and_titles(isolated_share_dir: Path, work_dir: KaosPath):
    first = await Session.create(work_dir)
    second = await Session.create(work_dir)

    _write_context_message(first.context_file, "old context message")
    _write_context_message(second.context_file, "new context message")
    _write_wire_turn(first.dir, "old session title")
    _write_wire_turn(second.dir, "new session title that is slightly longer")

    # make sure ordering differs
    now = time.time()
    os.utime(first.context_file, (now - 10, now - 10))
    os.utime(second.context_file, (now, now))
    sessions = await Session.list(work_dir)

    assert [s.id for s in sessions] == [second.id, first.id]
    assert sessions[0].title.startswith("new session title")
    assert sessions[1].title.startswith("old session title")


async def test_default_session_reuses_same_identity(
    isolated_share_dir: Path, work_dir: KaosPath
):
    first = await Session.default(work_dir, "shell")
    _write_context_message(first.context_file, "persisted user message")

    second = await Session.default(work_dir, "shell")

    assert first.id == default_session_id("shell")
    assert second.id == first.id
    assert second.context_file.read_text(encoding="utf-8") == first.context_file.read_text(
        encoding="utf-8"
    )


async def test_default_sessions_are_source_specific(
    isolated_share_dir: Path, work_dir: KaosPath
):
    shell = await Session.default(work_dir, "shell")
    print_session = await Session.default(work_dir, "print")
    wire = await Session.default(work_dir, "wire")
    acp = await Session.default(work_dir, "acp")

    assert shell.id == "shell-default"
    assert print_session.id == "print-default"
    assert wire.id == "wire-default"
    assert acp.id == "acp-default"
    assert {shell.id, print_session.id, wire.id, acp.id} == {
        "shell-default",
        "print-default",
        "wire-default",
        "acp-default",
    }


async def test_open_or_create_preserves_existing_tape(
    isolated_share_dir: Path, work_dir: KaosPath
):
    session = await Session.open_or_create(work_dir, "named")
    _write_context_message(session.context_file, "persisted user message")

    reopened = await Session.open_or_create(work_dir, "named")

    assert reopened.id == "named"
    assert reopened.context_file.read_text(encoding="utf-8") == session.context_file.read_text(
        encoding="utf-8"
    )


async def test_delete_removes_shared_tape_for_reused_session_id(
    isolated_share_dir: Path,
    work_dir: KaosPath,
):
    session = await Session.default(work_dir, "shell")
    _write_context_message(session.context_file, "persisted user message")

    await session.delete()

    assert not session.context_file.exists()
    recreated = await Session.default(work_dir, "shell")
    assert recreated.context_file.read_text(encoding="utf-8") == ""


async def test_bootstrap_only_tape_is_still_empty(
    isolated_share_dir: Path,
    work_dir: KaosPath,
):
    session = await Session.create(work_dir)
    _write_tape_entries(
        session.context_file,
        [
            TapeEntry.anchor("session/start", state={"owner": "human"}),
            TapeEntry.event(
                "handoff",
                {
                    "name": "session/start",
                    "state": {"owner": "human"},
                },
            ),
        ],
    )

    assert session.is_empty()


async def test_list_ignores_empty_sessions(isolated_share_dir: Path, work_dir: KaosPath):
    empty = await Session.create(work_dir)
    bootstrap_only = await Session.create(work_dir)
    populated = await Session.create(work_dir)

    _write_wire_metadata(empty.dir)
    _write_tape_entries(
        bootstrap_only.context_file,
        [
            TapeEntry.anchor("session/start", state={"owner": "human"}),
            TapeEntry.event(
                "handoff",
                {
                    "name": "session/start",
                    "state": {"owner": "human"},
                },
            ),
        ],
    )
    _write_context_message(populated.context_file, "persisted user message")
    _write_wire_turn(populated.dir, "populated session")

    sessions = await Session.list(work_dir)

    assert [s.id for s in sessions] == [populated.id]
    assert all(s.id != empty.id for s in sessions)
    assert all(s.id != bootstrap_only.id for s in sessions)


async def test_is_empty_ignores_context_metadata_only(
    isolated_share_dir: Path, work_dir: KaosPath
) -> None:
    session = await Session.create(work_dir)

    _write_context_records(
        session.context_file,
        {"role": "_system_prompt", "content": "Persisted prompt"},
        {"role": "_checkpoint", "id": 0},
        {"role": "_usage", "token_count": 42},
    )

    assert session.is_empty()


async def test_list_ignores_prompt_only_sessions(
    isolated_share_dir: Path, work_dir: KaosPath
) -> None:
    prompt_only = await Session.create(work_dir)
    populated = await Session.create(work_dir)

    _write_context_records(
        prompt_only.context_file,
        {"role": "_system_prompt", "content": "Persisted prompt"},
    )
    _write_context_message(populated.context_file, "persisted user message")
    _write_wire_turn(populated.dir, "populated session")

    sessions = await Session.list(work_dir)

    assert [s.id for s in sessions] == [populated.id]
    assert all(s.id != prompt_only.id for s in sessions)


async def test_create_named_session(isolated_share_dir: Path, work_dir: KaosPath):
    session_id = "my-named-session"
    session = await Session.create(work_dir, session_id)
    assert session.id == session_id
    assert session.dir.name == session_id

    # Verify we can find it
    found = await Session.find(work_dir, session_id)
    assert found is not None
    assert found.id == session_id
