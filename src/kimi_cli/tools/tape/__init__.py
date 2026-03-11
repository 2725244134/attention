from __future__ import annotations

from pathlib import Path
from typing import Any, override

from kosong.tooling import CallableTool2, ToolError, ToolOk, ToolReturnValue
from pydantic import BaseModel, Field

from kimi_cli.soul.denwarenji import denwa_renji
from kimi_cli.tape.render import render_tape_info, render_tape_search
from kimi_cli.tools.utils import load_desc


def _require_dmail() -> tuple[str, Any]:
    dmail = denwa_renji.require_dmail()
    return dmail.tape_name, dmail.tape_service


class TapeInfoParams(BaseModel):
    pass


class TapeSearchParams(BaseModel):
    query: str = Field(description="The search query string.")
    kinds: list[str] = Field(
        default_factory=list,
        description="Optional list of entry kinds to filter search results.",
    )
    limit: int = Field(
        default=10,
        ge=1,
        le=20,
        description="Maximum number of search results to return.",
    )
    start: str | None = Field(
        default=None,
        description="Optional start date to filter entries (ISO format).",
    )
    end: str | None = Field(
        default=None,
        description="Optional end date to filter entries (ISO format).",
    )


class TapeResetParams(BaseModel):
    archive: bool = Field(
        default=False,
        description="Archive the current tape before resetting it.",
    )


class TapeHandoffParams(BaseModel):
    name: str = Field(
        default="handoff",
        description="The name of the handoff anchor to add.",
    )
    summary: str | None = Field(
        default=None,
        description="Optional summary text to store at state.summary.",
    )
    state: dict[str, object] | None = Field(
        default=None,
        description="Optional anchor metadata to persist together with the new anchor.",
    )


class TapeInfo(CallableTool2[TapeInfoParams]):
    name = "tape.info"
    description = load_desc(Path(__file__).parent / "info.md")
    params = TapeInfoParams

    @override
    async def __call__(self, params: TapeInfoParams) -> ToolReturnValue:
        del params
        try:
            tape_name, tape_service = _require_dmail()
            info = await tape_service.info(tape_name)
        except RuntimeError as exc:
            return ToolError(message=str(exc), brief="No active tape")

        output = render_tape_info(info)
        return ToolOk(output=output, message="Loaded the active tape info.")


class TapeSearch(CallableTool2[TapeSearchParams]):
    name = "tape.search"
    description = load_desc(Path(__file__).parent / "search.md")
    params = TapeSearchParams

    @override
    async def __call__(self, params: TapeSearchParams) -> ToolReturnValue:
        try:
            tape_name, tape_service = _require_dmail()
            query = tape_service.query_tape(tape_name).query(params.query).limit(params.limit)
            if params.kinds:
                query = query.kinds(*params.kinds)
            if params.start or params.end:
                query = query.between_dates(params.start or "", params.end or "")
            entries = await tape_service.search(query)
        except RuntimeError as exc:
            return ToolError(message=str(exc), brief="No active tape")

        output = render_tape_search(entries)
        if not entries:
            return ToolOk(output=output, message="No matching tape entries found.")
        return ToolOk(output=output, message=f"Found {len(entries)} matching tape entries.")


class TapeReset(CallableTool2[TapeResetParams]):
    name = "tape.reset"
    description = load_desc(Path(__file__).parent / "reset.md")
    params = TapeResetParams

    @override
    async def __call__(self, params: TapeResetParams) -> ToolReturnValue:
        try:
            tape_name, tape_service = _require_dmail()
            result = await tape_service.reset(tape_name, archive=params.archive)
        except RuntimeError as exc:
            return ToolError(message=str(exc), brief="No active tape")
        return ToolOk(output=result, message="Reset the active tape.")


class TapeHandoff(CallableTool2[TapeHandoffParams]):
    name = "tape.handoff"
    description = load_desc(Path(__file__).parent / "handoff.md")
    params = TapeHandoffParams

    @override
    async def __call__(self, params: TapeHandoffParams) -> ToolReturnValue:
        try:
            tape_name, tape_service = _require_dmail()
            state = dict(params.state) if params.state is not None else None
            if params.summary is not None:
                state = state or {}
                state["summary"] = params.summary
            await tape_service.handoff(tape_name, name=params.name, state=state)
        except RuntimeError as exc:
            return ToolError(message=str(exc), brief="No active tape")

        return ToolOk(output=f"anchor added: {params.name}", message="Added a handoff anchor.")
__all__ = [
    "TapeHandoff",
    "TapeInfo",
    "TapeReset",
    "TapeSearch",
]
