from __future__ import annotations

from pathlib import Path

import pytest
import typer
from kaos.path import KaosPath

from kimi_cli.cli import default_session_source, resolve_session
from kimi_cli.session import default_session_id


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


@pytest.mark.parametrize("ui", ["shell", "print", "wire", "acp"])
async def test_default_resolution_reuses_stable_session_id(
    isolated_share_dir: Path,
    work_dir: KaosPath,
    ui: str,
):
    session = await resolve_session(work_dir, ui=ui, session_id=None, new_session=False)

    assert session.id == default_session_id(default_session_source(ui))  # type: ignore[arg-type]


async def test_new_session_creates_non_default_id(
    isolated_share_dir: Path,
    work_dir: KaosPath,
):
    session = await resolve_session(work_dir, ui="shell", session_id=None, new_session=True)

    assert session.id != default_session_id("shell")


async def test_existing_session_can_be_selected_explicitly(
    isolated_share_dir: Path,
    work_dir: KaosPath,
):
    default_session = await resolve_session(work_dir, ui="shell", session_id=None, new_session=False)

    selected = await resolve_session(
        work_dir,
        ui="print",
        session_id=default_session.id,
        new_session=False,
    )

    assert selected.id == default_session.id


async def test_missing_explicit_session_is_reported(
    isolated_share_dir: Path,
    work_dir: KaosPath,
):
    with pytest.raises(typer.BadParameter, match="Session not found for the working directory"):
        await resolve_session(work_dir, ui="shell", session_id="missing", new_session=False)
