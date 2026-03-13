from __future__ import annotations

import asyncio
import builtins
import json
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from textwrap import shorten
from typing import Literal

from kaos.path import KaosPath
from kosong.message import Message

from kimi_cli.metadata import Metadata, WorkDirMeta, load_metadata, save_metadata
from kimi_cli.session_state import SessionState, load_session_state, save_session_state
from kimi_cli.tape import get_tapes_dir, session_tape_name
from kimi_cli.utils.logging import logger
from kimi_cli.wire.file import WireFile
from kimi_cli.wire.types import TurnBegin

SessionSource = Literal["shell", "print", "wire", "acp"]


def default_session_id(source: SessionSource) -> str:
    """Build the stable default session id for a local entrypoint."""
    return f"{source}-default"


@dataclass(slots=True, kw_only=True)
class Session:
    """A session of a work directory."""

    # static metadata
    id: str
    """The session ID."""
    work_dir: KaosPath
    """The absolute path of the work directory."""
    work_dir_meta: WorkDirMeta
    """The metadata of the work directory."""
    context_file: Path
    """The absolute path to the active tape file."""
    tape_name: str
    """The stable tape name for this session."""
    wire_file: WireFile
    """The wire message log file wrapper."""
    state: SessionState
    """Persisted session state (approval and dynamic agent data)."""

    # refreshable metadata
    title: str
    """The title of the session."""
    updated_at: float
    """The timestamp of the last update to the session."""

    @property
    def dir(self) -> Path:
        """The absolute path of the session directory."""
        path = self.work_dir_meta.sessions_dir / self.id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def is_empty(self) -> bool:
        """Whether the session has any context history."""
        if not self.wire_file.is_empty():
            return False
        return not self._has_meaningful_tape_history(self.context_file)

    async def delete(self) -> None:
        """Delete the session directory and active tape."""
        session_dir = self.work_dir_meta.sessions_dir / self.id
        if self.context_file.exists():
            await asyncio.to_thread(self.context_file.unlink, True)
        if session_dir.exists():
            await asyncio.to_thread(shutil.rmtree, session_dir, True)

    def save_state(self) -> None:
        """Persist the session state to disk."""
        save_session_state(self.state, self.dir)

    async def refresh(self) -> None:
        self.title = f"Untitled ({self.id})"
        self.updated_at = self.context_file.stat().st_mtime if self.context_file.exists() else 0.0

        try:
            async for record in self.wire_file.iter_records():
                wire_msg = record.to_wire_message()
                if isinstance(wire_msg, TurnBegin):
                    title = shorten(
                        Message(role="user", content=wire_msg.user_input).extract_text(" "),
                        width=50,
                    )
                    self.title = f"{title} ({self.id})"
                    return
        except Exception:
            logger.exception(
                "Failed to derive session title from wire file {file}:",
                file=self.wire_file.path,
            )

    @staticmethod
    def _ensure_work_dir_meta(work_dir: KaosPath) -> tuple[Metadata, WorkDirMeta]:
        metadata = load_metadata()
        work_dir_meta = metadata.get_work_dir_meta(work_dir)
        if work_dir_meta is None:
            work_dir_meta = metadata.new_work_dir_meta(work_dir)
        return metadata, work_dir_meta

    @staticmethod
    def _is_bootstrap_anchor_record(record: dict[object, object]) -> bool:
        if record.get("kind") != "anchor":
            return False
        payload = record.get("payload")
        return payload == {
            "name": "session/start",
            "state": {"owner": "human"},
        }

    @staticmethod
    def _is_bootstrap_handoff_record(record: dict[object, object]) -> bool:
        if record.get("kind") != "event":
            return False
        payload = record.get("payload")
        return payload == {
            "name": "handoff",
            "data": {
                "name": "session/start",
                "state": {"owner": "human"},
            },
        }

    @staticmethod
    def _is_legacy_context_metadata_record(record: dict[object, object]) -> bool:
        role = record.get("role")
        return role in {"_system_prompt", "_checkpoint", "_usage"}

    @staticmethod
    def _has_meaningful_tape_history(context_file: Path) -> bool:
        try:
            with context_file.open(encoding="utf-8") as f:
                for line in f:
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        record = json.loads(stripped)
                    except json.JSONDecodeError:
                        logger.warning(
                            "Failed to parse tape line while checking emptiness: {context_file}",
                            context_file=context_file,
                        )
                        return True

                    if not isinstance(record, dict):
                        return True
                    if (
                        Session._is_bootstrap_anchor_record(record)
                        or Session._is_bootstrap_handoff_record(record)
                        or Session._is_legacy_context_metadata_record(record)
                    ):
                        continue
                    return True
        except FileNotFoundError:
            return False
        except OSError:
            logger.exception(
                "Failed to inspect tape file {context_file} while checking emptiness:",
                context_file=context_file,
            )
            return True
        return False

    @staticmethod
    def _resolve_context_file(
        work_dir: KaosPath,
        session_id: str,
        *,
        _context_file: Path | None = None,
    ) -> tuple[str, Path]:
        if _context_file is None:
            tape_name = session_tape_name(session_id, Path(str(work_dir)))
            return tape_name, get_tapes_dir() / f"{tape_name}.jsonl"

        logger.warning("Using provided context file: {context_file}", context_file=_context_file)
        _context_file.parent.mkdir(parents=True, exist_ok=True)
        if _context_file.exists():
            assert _context_file.is_file()
        return _context_file.stem, _context_file

    @staticmethod
    async def _build(
        *,
        work_dir: KaosPath,
        work_dir_meta: WorkDirMeta,
        session_id: str,
        tape_name: str,
        context_file: Path,
    ) -> Session:
        session_dir = work_dir_meta.sessions_dir / session_id
        session_dir.mkdir(parents=True, exist_ok=True)
        session = Session(
            id=session_id,
            work_dir=work_dir,
            work_dir_meta=work_dir_meta,
            context_file=context_file,
            tape_name=tape_name,
            wire_file=WireFile(path=session_dir / "wire.jsonl"),
            state=load_session_state(session_dir),
            title="",
            updated_at=0.0,
        )
        await session.refresh()
        return session

    @staticmethod
    async def create(
        work_dir: KaosPath,
        session_id: str | None = None,
        _context_file: Path | None = None,
    ) -> Session:
        """Create a new session for a work directory."""
        work_dir = work_dir.canonical()
        logger.debug("Creating new session for work directory: {work_dir}", work_dir=work_dir)

        if session_id is None:
            session_id = str(uuid.uuid4())
        metadata, work_dir_meta = Session._ensure_work_dir_meta(work_dir)
        tape_name, context_file = Session._resolve_context_file(
            work_dir, session_id, _context_file=_context_file
        )

        if context_file.exists():
            logger.warning(
                "Context file already exists, truncating: {context_file}", context_file=context_file
            )
            context_file.unlink()
        context_file.parent.mkdir(parents=True, exist_ok=True)
        context_file.touch()

        save_metadata(metadata)
        return await Session._build(
            work_dir=work_dir,
            work_dir_meta=work_dir_meta,
            session_id=session_id,
            tape_name=tape_name,
            context_file=context_file,
        )

    @staticmethod
    async def open_or_create(
        work_dir: KaosPath,
        session_id: str,
        *,
        _context_file: Path | None = None,
    ) -> Session:
        """Open an existing session or create it without truncating the tape."""
        work_dir = work_dir.canonical()
        logger.debug(
            "Opening or creating session for work directory: {work_dir}, session ID: {session_id}",
            work_dir=work_dir,
            session_id=session_id,
        )

        metadata, work_dir_meta = Session._ensure_work_dir_meta(work_dir)
        tape_name, context_file = Session._resolve_context_file(
            work_dir, session_id, _context_file=_context_file
        )

        context_file.parent.mkdir(parents=True, exist_ok=True)
        if not context_file.exists():
            context_file.touch()

        save_metadata(metadata)
        return await Session._build(
            work_dir=work_dir,
            work_dir_meta=work_dir_meta,
            session_id=session_id,
            tape_name=tape_name,
            context_file=context_file,
        )

    @staticmethod
    async def default(work_dir: KaosPath, source: SessionSource) -> Session:
        """Open or create the stable default session for a local entrypoint."""
        return await Session.open_or_create(work_dir, default_session_id(source))

    @staticmethod
    async def find(work_dir: KaosPath, session_id: str) -> Session | None:
        """Find a session by work directory and session ID."""
        work_dir = work_dir.canonical()
        logger.debug(
            "Finding session for work directory: {work_dir}, session ID: {session_id}",
            work_dir=work_dir,
            session_id=session_id,
        )

        metadata = load_metadata()
        work_dir_meta = metadata.get_work_dir_meta(work_dir)
        if work_dir_meta is None:
            logger.debug("Work directory never been used")
            return None

        session_dir = work_dir_meta.sessions_dir / session_id
        if not session_dir.is_dir():
            logger.debug("Session directory not found: {session_dir}", session_dir=session_dir)
            return None

        tape_name, context_file = Session._resolve_context_file(work_dir, session_id)
        return await Session._build(
            work_dir=work_dir,
            work_dir_meta=work_dir_meta,
            session_id=session_id,
            tape_name=tape_name,
            context_file=context_file,
        )

    @staticmethod
    async def list(work_dir: KaosPath) -> builtins.list[Session]:
        """List all sessions for a work directory."""
        work_dir = work_dir.canonical()
        logger.debug("Listing sessions for work directory: {work_dir}", work_dir=work_dir)

        metadata = load_metadata()
        work_dir_meta = metadata.get_work_dir_meta(work_dir)
        if work_dir_meta is None:
            logger.debug("Work directory never been used")
            return []

        session_ids = {path.name for path in work_dir_meta.sessions_dir.iterdir() if path.is_dir()}

        sessions: list[Session] = []
        for session_id in session_ids:
            session_dir = work_dir_meta.sessions_dir / session_id
            if not session_dir.is_dir():
                logger.debug("Session directory not found: {session_dir}", session_dir=session_dir)
                continue
            tape_name, context_file = Session._resolve_context_file(work_dir, session_id)
            session = await Session._build(
                work_dir=work_dir,
                work_dir_meta=work_dir_meta,
                session_id=session_id,
                tape_name=tape_name,
                context_file=context_file,
            )
            if session.is_empty():
                logger.debug(
                    "Session context file is empty: {context_file}", context_file=context_file
                )
                continue
            sessions.append(session)
        sessions.sort(key=lambda session: session.updated_at, reverse=True)
        return sessions
