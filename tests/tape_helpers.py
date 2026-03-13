from __future__ import annotations

from pathlib import Path

from kimi_cli.soul.context import Context
from kimi_cli.tape import FileTapeStore, TapeService


def make_test_context(tmp_path: Path, *, tape_name: str = "history") -> Context:
    return Context(
        tape_service=TapeService(
            store=FileTapeStore(tmp_path / "tapes"),
            archive_dir=tmp_path / "tape-archives",
        ),
        tape_name=tape_name,
    )
