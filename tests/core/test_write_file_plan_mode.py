"""Tests for WriteFile plan mode integration."""

from __future__ import annotations

from pathlib import Path

from kaos.path import KaosPath
from kosong.tooling import ToolReturnValue

from kimi_cli.soul.agent import Runtime
from kimi_cli.tools.file.write import Params, WriteFile
from tests.conftest import tool_call_context


class TestWriteFilePlanMode:
    async def test_plan_file_write(
        self, runtime: Runtime, temp_work_dir: KaosPath, tmp_path: Path
    ) -> None:
        """Writing to the plan file should succeed in plan mode."""
        with tool_call_context("WriteFile"):
            tool = WriteFile(runtime)
            plan_path = tmp_path / "plans" / "test-plan.md"
            tool.bind_plan_mode(
                checker=lambda: True,
                path_getter=lambda: plan_path,
            )

            result = await tool(
                Params(
                    path=str(plan_path),
                    content="# My Plan",
                )
            )

        assert isinstance(result, ToolReturnValue)
        assert not result.is_error
        assert plan_path.exists()
        assert plan_path.read_text() == "# My Plan"

    async def test_no_plan_mode_normal_flow(
        self, runtime: Runtime, temp_work_dir: KaosPath
    ) -> None:
        """Without plan mode binding, writes proceed normally."""
        target = temp_work_dir / "normal.txt"
        with tool_call_context("WriteFile"):
            tool = WriteFile(runtime)
            result = await tool(
                Params(
                    path=str(target),
                    content="hello",
                )
            )

        assert isinstance(result, ToolReturnValue)
        assert not result.is_error

    async def test_plan_file_creates_parent_dir(
        self, runtime: Runtime, temp_work_dir: KaosPath, tmp_path: Path
    ) -> None:
        """Plan file writes should auto-create parent directories."""
        plan_path = tmp_path / "deep" / "nested" / "plan.md"
        with tool_call_context("WriteFile"):
            tool = WriteFile(runtime)
            tool.bind_plan_mode(
                checker=lambda: True,
                path_getter=lambda: plan_path,
            )

            result = await tool(
                Params(
                    path=str(plan_path),
                    content="# Deep Plan",
                )
            )

        assert isinstance(result, ToolReturnValue)
        assert not result.is_error
        assert plan_path.exists()
        assert plan_path.read_text() == "# Deep Plan"
