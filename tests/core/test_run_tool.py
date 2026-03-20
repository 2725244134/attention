from __future__ import annotations

import tempfile
from pathlib import Path

from kaos.path import KaosPath

from kimi_cli.soul.agent import Runtime
from kimi_cli.soul.toolset import KimiToolset
from kimi_cli.tools.run import Run, parse_chain, tokenize


def _run_tool_with_file_commands(runtime: Runtime) -> Run:
    toolset = KimiToolset()
    toolset.load_tools(
        [
            "kimi_cli.tools.file:ReadFile",
            "kimi_cli.tools.file:ReadMediaFile",
            "kimi_cli.tools.file:Glob",
            "kimi_cli.tools.file:Grep",
            "kimi_cli.tools.file:WriteFile",
            "kimi_cli.tools.file:StrReplaceFile",
        ],
        {
            Runtime: runtime,
        },
    )
    return Run(toolset)


def test_tokenize_respects_quotes():
    assert tokenize('shell "echo hello world"') == ["shell", "echo hello world"]


def test_parse_chain_supports_pipe_and_and():
    segments = parse_chain("shell ls | grep foo && help shell")
    assert [segment.command for segment in segments] == ["shell ls", "grep foo", "help shell"]
    assert [segment.operator for segment in segments] == ["|", "&&", None]


async def test_run_help_lists_first_class_commands():
    run_tool = Run(KimiToolset())

    result = await run_tool.call({"command": "help", "stdin": ""})

    assert result.is_error is False
    assert isinstance(result.output, str)
    assert "shell" in result.output
    assert "read" in result.output
    assert "grep" in result.output
    assert "  tool —" not in result.output
    assert "  mcp —" not in result.output


async def test_run_help_for_command_shows_usage():
    run_tool = Run(KimiToolset())

    result = await run_tool.call({"command": "help read", "stdin": ""})

    assert result.is_error is False
    assert result.output == "read — read a text file\n\nUsage:\n  read <path> [line_offset] [n_lines]\n\nExamples:\n  read src/kimi_cli/app.py\n  read /tmp/x.txt 20 50"


async def test_run_invoke_uses_native_return_value_path():
    toolset = KimiToolset()
    run_tool = Run(toolset)

    result = await run_tool._registry._invoke("ReadFile", {"path": "/definitely/missing/file.txt"})

    assert result.is_error is True


async def test_run_grep_rejects_path_outside_workspace(
    runtime: Runtime,
    outside_file: Path,
):
    run_tool = _run_tool_with_file_commands(runtime)

    result = await run_tool.call(
        {"command": f"grep secret {outside_file.parent}", "stdin": ""}
    )

    assert result.is_error is True
    assert "outside the workspace" in result.message


async def test_run_grep_allows_additional_dirs(runtime: Runtime):
    with tempfile.TemporaryDirectory() as tmpdir:
        extra_dir = KaosPath.unsafe_from_local_path(Path(tmpdir).resolve())
        runtime.additional_dirs.append(extra_dir)
        await (extra_dir / "notes.txt").write_text("alpha\nneedle\nomega\n")

        run_tool = _run_tool_with_file_commands(runtime)
        result = await run_tool.call(
            {"command": f"grep needle {extra_dir}", "stdin": ""}
        )

        assert result.is_error is False
        assert isinstance(result.output, str)
        assert "needle" in result.output
