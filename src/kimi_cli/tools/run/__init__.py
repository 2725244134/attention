from __future__ import annotations

import json

from kaos.path import KaosPath
from kosong.tooling import CallableTool2, Tool, ToolError, ToolReturnValue
from pydantic import BaseModel, Field

from kimi_cli.soul.commands import CommandAdapter, CommandRegistry, CommandRuntime, CommandSpec
from kimi_cli.soul.commands import parse_chain as parse_chain
from kimi_cli.soul.commands import tokenize as tokenize
from kimi_cli.soul.toolset import KimiToolset
from kimi_cli.utils.path import is_within_workspace


class Params(BaseModel):
    command: str = Field(description="Unix-style command to execute.")
    stdin: str = Field(default="", description="Optional standard input for the command.")


class RunCommandRegistry:
    def __init__(self, toolset: KimiToolset):
        self._toolset = toolset
        self._adapter = CommandAdapter(toolset)
        self._registry = CommandRegistry()
        self._register_commands()
        self._runtime = CommandRuntime(self._registry)

    def compact_help(self) -> str:
        return self._registry.compact_help()

    def render_help(self, name: str | None = None) -> str:
        return self._registry.render_help(name)

    async def exec(self, command: str, stdin: str) -> ToolReturnValue:
        return await self._runtime.exec(command, stdin)

    def _register(self, spec: CommandSpec) -> None:
        self._registry.register(spec)

    def _register_commands(self) -> None:
        self._register(
            CommandSpec(
                name="help",
                summary="show command help",
                usage=["help", "help <command>"],
                examples=["help", "help shell", "help read"],
                handler=self._help,
            )
        )
        self._register(
            CommandSpec(
                name="shell",
                summary="run a shell command",
                usage=["shell <command...>"],
                examples=["shell ls", "shell pytest tests/core/test_config.py"],
                handler=self._shell,
            )
        )
        self._register(
            CommandSpec(
                name="read",
                summary="read a text file",
                usage=["read <path> [line_offset] [n_lines]"],
                examples=["read src/kimi_cli/app.py", "read /tmp/x.txt 20 50"],
                handler=self._read,
            )
        )
        self._register(
            CommandSpec(
                name="read-media",
                summary="read an image or video file",
                usage=["read-media <path>"],
                examples=["read-media screenshot.png"],
                handler=self._read_media,
            )
        )
        self._register(
            CommandSpec(
                name="glob",
                summary="match files by glob pattern",
                usage=["glob <pattern> [directory]"],
                examples=["glob '**/*.py' /abs/project"],
                handler=self._glob,
            )
        )
        self._register(
            CommandSpec(
                name="grep",
                summary="search file contents",
                usage=["grep <pattern> [path]"],
                examples=["grep ToolCall src", "grep 'run_only' /abs/repo"],
                handler=self._grep,
            )
        )
        self._register(
            CommandSpec(
                name="write",
                summary="write or append a file",
                usage=["write <path> [content]", "write <path> --append [content]"],
                examples=["write notes.txt 'hello'", "write out.txt --append"],
                handler=self._write,
            )
        )
        self._register(
            CommandSpec(
                name="edit",
                summary="replace text in a file",
                usage=["edit <path> <old> <new> [--all]"],
                examples=["edit app.py 'foo' 'bar'", "edit x.py 'a' 'b' --all"],
                handler=self._edit,
            )
        )
        self._register(
            CommandSpec(
                name="search",
                summary="search the web",
                usage=["search <query...>"],
                examples=["search latest OpenAI responses API docs"],
                handler=self._search,
            )
        )
        self._register(
            CommandSpec(
                name="fetch",
                summary="fetch a URL",
                usage=["fetch <url>"],
                examples=["fetch https://example.com"],
                handler=self._fetch,
            )
        )
        self._register(
            CommandSpec(
                name="task",
                summary="launch a subagent task",
                usage=["task <prompt...>"],
                examples=["task summarize current architecture"],
                handler=self._task,
            )
        )
        self._register(
            CommandSpec(
                name="todo",
                summary="update todo list from JSON",
                usage=["todo <json-array>"],
                examples=["todo '[{\"title\":\"x\",\"status\":\"pending\"}]'"],
                handler=self._todo,
            )
        )
        self._register(
            CommandSpec(
                name="tape",
                summary="inspect or modify the active tape",
                usage=[
                    "tape info",
                    "tape search <query>",
                    "tape reset [--archive]",
                    "tape handoff <name> [summary]",
                ],
                examples=["tape info", "tape search auth", "tape handoff handoff-1"],
                handler=self._tape,
            )
        )

    async def _invoke(self, tool_name: str, arguments: dict[str, object]) -> ToolReturnValue:
        return await self._adapter.invoke(tool_name, arguments)

    def _parse_json(self, value: str) -> object:
        return self._adapter.parse_json(value)

    def _command_text(self, args: list[str], stdin: str) -> str:
        return self._adapter.command_text(args, stdin)

    def _workspace_scope(self) -> tuple[KaosPath, list[KaosPath]] | None:
        for tool_name in ("ReadFile", "ReadMediaFile", "Glob", "WriteFile", "StrReplaceFile"):
            tool = self._toolset.find(tool_name)
            if tool is None:
                continue
            work_dir = getattr(tool, "_work_dir", None)
            additional_dirs = getattr(tool, "_additional_dirs", None)
            if isinstance(work_dir, KaosPath) and isinstance(additional_dirs, list):
                return work_dir, additional_dirs
        return None

    def _resolve_grep_path(self, raw_path: str) -> ToolReturnValue | str:
        scope = self._workspace_scope()
        if scope is None:
            return raw_path

        work_dir, additional_dirs = scope
        path = KaosPath(raw_path).expanduser()
        resolved = path.canonical() if path.is_absolute() else (work_dir / path).canonical()

        if not is_within_workspace(resolved, work_dir, additional_dirs):
            return ToolError(
                message=(
                    f"`{raw_path}` is outside the workspace. "
                    "You can only search within the working directory and additional directories."
                ),
                brief="Path outside workspace",
            )

        return str(resolved)

    async def _help(self, args: list[str], stdin: str, command: str) -> ToolReturnValue:
        del stdin, command
        name = args[0] if args else None
        return ToolReturnValue(
            is_error=False,
            output=self.render_help(name),
            message="Rendered help.",
            display=[],
        )

    async def _shell(self, args: list[str], stdin: str, command: str) -> ToolReturnValue:
        del command
        command_text = self._command_text(args, stdin)
        if not command_text:
            return ToolError(message="Usage: shell <command...>", brief="Empty shell command")
        return await self._invoke("Shell", {"command": command_text})

    async def _read(self, args: list[str], stdin: str, command: str) -> ToolReturnValue:
        del stdin, command
        if not args:
            return ToolError(message="Usage: read <path> [line_offset] [n_lines]", brief="Missing path")
        payload: dict[str, object] = {"path": args[0]}
        if len(args) >= 2:
            payload["line_offset"] = int(args[1])
        if len(args) >= 3:
            payload["n_lines"] = int(args[2])
        return await self._invoke("ReadFile", payload)

    async def _read_media(self, args: list[str], stdin: str, command: str) -> ToolReturnValue:
        del stdin, command
        if not args:
            return ToolError(message="Usage: read-media <path>", brief="Missing path")
        return await self._invoke("ReadMediaFile", {"path": args[0]})

    async def _glob(self, args: list[str], stdin: str, command: str) -> ToolReturnValue:
        del stdin, command
        if not args:
            return ToolError(message="Usage: glob <pattern> [directory]", brief="Missing pattern")
        payload: dict[str, object] = {"pattern": args[0]}
        if len(args) >= 2:
            payload["directory"] = args[1]
        return await self._invoke("Glob", payload)

    async def _grep(self, args: list[str], stdin: str, command: str) -> ToolReturnValue:
        del stdin, command
        if not args:
            return ToolError(message="Usage: grep <pattern> [path]", brief="Missing pattern")
        payload: dict[str, object] = {"pattern": args[0], "output_mode": "content", "-n": True}
        if len(args) >= 2:
            resolved_path = self._resolve_grep_path(args[1])
            if isinstance(resolved_path, ToolReturnValue):
                return resolved_path
            payload["path"] = resolved_path
        return await self._invoke("Grep", payload)

    async def _write(self, args: list[str], stdin: str, command: str) -> ToolReturnValue:
        del command
        if not args:
            return ToolError(message="Usage: write <path> [content]", brief="Missing path")
        append = False
        filtered_args: list[str] = []
        for arg in args[1:]:
            if arg == "--append":
                append = True
            else:
                filtered_args.append(arg)
        content = " ".join(filtered_args)
        if stdin:
            content = stdin
        return await self._invoke(
            "WriteFile",
            {"path": args[0], "content": content, "mode": "append" if append else "overwrite"},
        )

    async def _edit(self, args: list[str], stdin: str, command: str) -> ToolReturnValue:
        del stdin, command
        if len(args) < 3:
            return ToolError(
                message="Usage: edit <path> <old> <new> [--all]",
                brief="Invalid edit command",
            )
        replace_all = False
        filtered = []
        for arg in args[1:]:
            if arg == "--all":
                replace_all = True
            else:
                filtered.append(arg)
        if len(filtered) < 2:
            return ToolError(
                message="Usage: edit <path> <old> <new> [--all]",
                brief="Invalid edit command",
            )
        return await self._invoke(
            "StrReplaceFile",
            {
                "path": args[0],
                "edit": {
                    "old": filtered[0],
                    "new": filtered[1],
                    "replace_all": replace_all,
                },
            },
        )

    async def _search(self, args: list[str], stdin: str, command: str) -> ToolReturnValue:
        del command
        query = self._command_text(args, stdin)
        if not query:
            return ToolError(message="Usage: search <query...>", brief="Missing query")
        return await self._invoke("SearchWeb", {"query": query})

    async def _fetch(self, args: list[str], stdin: str, command: str) -> ToolReturnValue:
        del command
        url = self._command_text(args, stdin)
        if not url:
            return ToolError(message="Usage: fetch <url>", brief="Missing URL")
        return await self._invoke("FetchURL", {"url": url})

    async def _task(self, args: list[str], stdin: str, command: str) -> ToolReturnValue:
        del command
        prompt = self._command_text(args, stdin)
        if not prompt:
            return ToolError(message="Usage: task <prompt...>", brief="Missing task prompt")
        return await self._invoke("Task", {"prompt": prompt})

    async def _todo(self, args: list[str], stdin: str, command: str) -> ToolReturnValue:
        del command
        raw = self._command_text(args, stdin)
        if not raw:
            return ToolError(message="Usage: todo <json-array>", brief="Missing todo payload")
        try:
            todos = self._parse_json(raw)
        except json.JSONDecodeError as exc:
            return ToolError(message=f"Invalid todo JSON: {exc}", brief="Invalid JSON")
        return await self._invoke("SetTodoList", {"todos": todos})

    async def _tape(self, args: list[str], stdin: str, command: str) -> ToolReturnValue:
        del command, stdin
        if not args or args[0] == "info":
            return await self._invoke("tape_info", {})
        subcommand = args[0]
        if subcommand == "search":
            query = " ".join(args[1:]).strip()
            if not query:
                return ToolError(message="Usage: tape search <query>", brief="Missing query")
            return await self._invoke("tape_search", {"query": query})
        if subcommand == "reset":
            return await self._invoke("tape_reset", {"archive": "--archive" in args[1:]})
        if subcommand == "handoff":
            if len(args) < 2:
                return ToolError(
                    message="Usage: tape handoff <name> [summary]",
                    brief="Missing handoff name",
                )
            payload: dict[str, object] = {"name": args[1]}
            if len(args) > 2:
                payload["summary"] = " ".join(args[2:]).strip()
            return await self._invoke("tape_handoff", payload)
        return ToolError(message=f"Unknown tape subcommand `{subcommand}`.", brief="Unknown tape command")


class Run(CallableTool2[Params]):
    name = "run"
    description = RunCommandRegistry(KimiToolset()).compact_help()
    params = Params

    def __init__(self, toolset: KimiToolset):
        self._toolset = toolset
        self._registry = RunCommandRegistry(toolset)
        super().__init__()

    @property
    def base(self) -> Tool:
        description = self._registry.compact_help()
        if self._base.description != description:
            self._base = Tool(
                name=self._base.name,
                description=description,
                parameters=self._base.parameters,
            )
        return self._base

    async def __call__(self, params: Params) -> ToolReturnValue:
        return await self._registry.exec(params.command, params.stdin)
