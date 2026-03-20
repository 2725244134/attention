from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Awaitable, Callable, Literal

from kosong.message import TextPart
from kosong.tooling import ToolError, ToolReturnValue

from kimi_cli.soul.toolset import KimiToolset


type ChainOperator = Literal["|", "&&", "||", ";"]


@dataclass(slots=True)
class CommandSegment:
    command: str
    operator: ChainOperator | None = None


@dataclass(slots=True)
class CommandSpec:
    name: str
    summary: str
    usage: list[str]
    examples: list[str]
    handler: Callable[[list[str], str, str], Awaitable[ToolReturnValue]]


class CommandRegistry:
    def __init__(self) -> None:
        self._commands: dict[str, CommandSpec] = {}

    def register(self, spec: CommandSpec) -> None:
        self._commands[spec.name] = spec

    def get(self, name: str) -> CommandSpec | None:
        return self._commands.get(name)

    def compact_help(self) -> str:
        lines = [
            'Your ONLY tool. Execute commands via run(command="...").',
            'Think in commands, not named tools.',
            'Supports chaining: cmd1 && cmd2, cmd1 || cmd2, cmd1 | cmd2, cmd1 ; cmd2.',
            'If unsure, run `help` or `<command> --help`; do not guess arguments.',
            '',
            'Available commands:',
        ]
        for name in sorted(self._commands):
            lines.append(f"  {name} — {self._commands[name].summary}")
        return "\n".join(lines)

    def render_help(self, name: str | None = None) -> str:
        if not name:
            return self.compact_help()
        spec = self._commands.get(name)
        if spec is None:
            available = ", ".join(sorted(self._commands))
            return f"Unknown command `{name}`. Available commands: {available}"
        lines = [f"{spec.name} — {spec.summary}", "", "Usage:"]
        lines.extend(f"  {usage}" for usage in spec.usage)
        if spec.examples:
            lines.extend(["", "Examples:"])
            lines.extend(f"  {example}" for example in spec.examples)
        return "\n".join(lines)


class CommandRuntime:
    def __init__(self, registry: CommandRegistry):
        self._registry = registry

    async def exec(self, command: str, stdin: str) -> ToolReturnValue:
        segments = parse_chain(command)
        if not segments:
            return ToolError(message="Empty command.", brief="Empty command")
        if len(segments) == 1 and segments[0].command.strip() in {"help", "--help"}:
            return self._ok_text(self._registry.render_help(), message="Rendered help.")

        collected_outputs: list[str] = []
        collected_display = []
        last_output = stdin
        last_success = True
        previous_operator: ChainOperator | None = None
        last_result: ToolReturnValue | None = None

        for segment in segments:
            if previous_operator == "&&" and not last_success:
                previous_operator = segment.operator
                continue
            if previous_operator == "||" and last_success:
                previous_operator = segment.operator
                continue

            segment_stdin = last_output if previous_operator == "|" else (stdin if last_result is None else "")
            result = await self._exec_single(segment.command, segment_stdin)
            last_result = result
            collected_display.extend(result.display)
            last_success = not result.is_error

            text_output = self._stringify_output(result)
            if previous_operator == "|":
                last_output = text_output
            elif text_output:
                collected_outputs.append(text_output)
                last_output = text_output
            else:
                last_output = ""

            if result.is_error and segment.operator not in {"||", None}:
                return ToolReturnValue(
                    is_error=True,
                    output=text_output,
                    message=result.message,
                    display=collected_display,
                    extras=result.extras,
                )

            previous_operator = segment.operator

        if last_result is None:
            return ToolError(message="No command executed.", brief="No command executed")
        if len(segments) == 1:
            return last_result
        return ToolReturnValue(
            is_error=last_result.is_error,
            output="\n".join(out for out in collected_outputs if out),
            message=last_result.message,
            display=collected_display,
            extras=last_result.extras,
        )

    async def _exec_single(self, command: str, stdin: str) -> ToolReturnValue:
        parts = tokenize(command)
        if not parts:
            return ToolError(message="Empty command.", brief="Empty command")
        if parts[0] == "--help":
            return self._ok_text(self._registry.render_help(), message="Rendered help.")
        if len(parts) == 2 and parts[1] == "--help":
            return self._ok_text(self._registry.render_help(parts[0]), message="Rendered help.")
        spec = self._registry.get(parts[0])
        if spec is None:
            return ToolError(
                message=f"Unknown command `{parts[0]}`. Try `help`.",
                brief="Unknown command",
            )
        return await spec.handler(parts[1:], stdin, command)

    def _ok_text(self, text: str, *, message: str) -> ToolReturnValue:
        return ToolReturnValue(is_error=False, output=text, message=message, display=[])

    def _stringify_output(self, result: ToolReturnValue) -> str:
        if isinstance(result.output, str):
            return result.output
        if all(isinstance(part, TextPart) for part in result.output):
            return "".join(part.text for part in result.output if isinstance(part, TextPart))
        return ""


class CommandAdapter:
    def __init__(self, toolset: KimiToolset):
        self._toolset = toolset

    async def invoke(self, tool_name: str, arguments: dict[str, object]) -> ToolReturnValue:
        result = self._toolset.invoke_return_value(tool_name, arguments)
        if hasattr(result, "__await__"):
            result = await result
        return result

    def parse_json(self, value: str) -> object:
        return json.loads(value)

    def command_text(self, args: list[str], stdin: str) -> str:
        text = " ".join(args).strip()
        if text:
            return text
        return stdin.strip()


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    current: list[str] = []
    in_quote = False
    quote_char = ""

    for ch in text:
        if in_quote:
            if ch == quote_char:
                in_quote = False
            else:
                current.append(ch)
            continue
        if ch in {"'", '"'}:
            in_quote = True
            quote_char = ch
            continue
        if ch in {" ", "\t"}:
            if current:
                tokens.append("".join(current))
                current = []
            continue
        current.append(ch)

    if current:
        tokens.append("".join(current))
    return tokens


def parse_chain(command: str) -> list[CommandSegment]:
    segments: list[CommandSegment] = []
    current: list[str] = []
    in_quote = False
    quote_char = ""
    i = 0

    def _flush(operator: ChainOperator | None) -> None:
        text = "".join(current).strip()
        if text:
            segments.append(CommandSegment(command=text, operator=operator))
        current.clear()

    while i < len(command):
        ch = command[i]
        if in_quote:
            if ch == quote_char:
                in_quote = False
            current.append(ch)
            i += 1
            continue
        if ch in {"'", '"'}:
            in_quote = True
            quote_char = ch
            current.append(ch)
            i += 1
            continue
        if command.startswith("&&", i):
            _flush("&&")
            i += 2
            continue
        if command.startswith("||", i):
            _flush("||")
            i += 2
            continue
        if ch == "|":
            _flush("|")
            i += 1
            continue
        if ch == ";":
            _flush(";")
            i += 1
            continue
        current.append(ch)
        i += 1

    _flush(None)
    return segments
