import asyncio
from pathlib import Path
from typing import Any, override

from kosong.tooling import CallableTool2, ToolError, ToolOk, ToolReturnValue
from pydantic import BaseModel, Field

from kimi_cli.llm import LLM, create_llm
from kimi_cli.soul import MaxStepsReached, get_wire_or_none, run_soul
from kimi_cli.soul.agent import Agent, Runtime
from kimi_cli.soul.context import Context
from kimi_cli.soul.denwarenji import DMail, denwa_renji
from kimi_cli.soul.kimisoul import KimiSoul
from kimi_cli.soul.toolset import get_current_tool_call_or_none
from kimi_cli.tools.utils import load_desc
from kimi_cli.wire import Wire
from kimi_cli.wire.types import (
    ApprovalRequest,
    ApprovalResponse,
    QuestionRequest,
    SubagentEvent,
    ToolCallRequest,
    WireMessage,
)

# Maximum continuation attempts for task summary
MAX_CONTINUE_ATTEMPTS = 1


CONTINUE_PROMPT = """
Your previous response was too brief. Please provide a more comprehensive summary that includes:

1. Specific technical details and implementations
2. Complete code examples if relevant
3. Detailed findings and analysis
4. All important information that should be aware of by the caller
""".strip()


class Params(BaseModel):
    prompt: str = Field(
        description=(
            "The task for the subagent to perform. "
            "You must provide a detailed prompt with all necessary background information "
            "because the subagent cannot see anything in your context."
        )
    )
    session: str = Field(
        default="temp",
        description=(
            "Session strategy for the subagent. Use `temp` for an isolated disposable "
            "session, `inherit` to reuse the current active session, or provide a custom "
            "session ID for a dedicated persistent session."
        ),
    )
    model: str | None = Field(
        default=None,
        description="Optional model name override for the selected subagent run.",
    )
    allowed_tools: list[str] | None = Field(
        default=None,
        description="Optional allowlist of tool names visible to the subagent.",
    )
    allowed_skills: list[str] | None = Field(
        default=None,
        description="Optional allowlist of skill names exposed as slash commands to the subagent.",
    )


class Task(CallableTool2[Params]):
    name: str = "Task"
    params: type[Params] = Params

    def __init__(self, runtime: Runtime):
        super().__init__(description=load_desc(Path(__file__).parent / "task.md"))
        self._runtime = runtime

    @override
    async def __call__(self, params: Params) -> ToolReturnValue:
        try:
            result = await self._run_subagent(params)
            return result
        except Exception as e:
            return ToolError(
                message=f"Failed to run subagent: {e}",
                brief="Failed to run subagent",
            )

    @staticmethod
    def _thinking_enabled(llm: LLM | None) -> bool | None:
        if llm is None:
            return None
        effort = llm.chat_provider.thinking_effort
        if effort is None:
            return None
        return effort != "off"

    def _build_llm_override(
        self,
        agent: Agent,
        *,
        model_name: str | None,
        session_id: str,
    ) -> LLM | None:
        if model_name is None:
            return None

        base_llm = agent.runtime.llm
        if base_llm is None:
            raise RuntimeError("The selected subagent does not have an active LLM.")
        if model_name == base_llm.model_name:
            return base_llm
        if base_llm.provider_config is None or base_llm.model_config is None:
            raise RuntimeError(
                "The selected subagent cannot override models because its provider/model "
                "configuration is unavailable."
            )

        provider = base_llm.provider_config.model_copy(deep=True)
        model = base_llm.model_config.model_copy(deep=True)
        model.model = model_name
        override = create_llm(
            provider,
            model,
            thinking=self._thinking_enabled(base_llm),
            session_id=session_id,
            oauth=agent.runtime.oauth,
        )
        if override is None:
            raise RuntimeError(f"Failed to create model override '{model_name}'.")
        return override

    @staticmethod
    def _current_agent(dmail: DMail) -> Agent:
        agent = dmail.state.get("_runtime_agent")
        if not isinstance(agent, Agent):
            raise RuntimeError("Current runtime agent is unavailable in the active DMail state.")
        return agent

    def _build_subagent_state(
        self,
        *,
        agent: Agent,
        dmail: DMail,
        params: Params,
        session_id: str,
    ) -> dict[str, Any]:
        state = dict(dmail.state)
        state["session_id"] = session_id
        state["_runtime_agent"] = agent
        state["_runtime_agent_name"] = agent.name
        if params.allowed_tools is not None:
            state["allowed_tools"] = list(params.allowed_tools)
        if params.allowed_skills is not None:
            state["allowed_skills"] = list(params.allowed_skills)
        return state

    async def _run_subagent(self, params: Params) -> ToolReturnValue:
        """Run subagent with optional continuation for task summary."""
        super_wire = get_wire_or_none()
        assert super_wire is not None
        current_tool_call = get_current_tool_call_or_none()
        assert current_tool_call is not None
        current_tool_call_id = current_tool_call.id
        dmail = denwa_renji.require_dmail()
        agent = self._current_agent(dmail)

        def _super_wire_send(msg: WireMessage) -> None:
            if isinstance(
                msg,
                ApprovalRequest | ApprovalResponse | ToolCallRequest | QuestionRequest,
            ):
                # Requests (and their resolution signals) should stay at the root wire level.
                super_wire.soul_side.send(msg)
                return

            event = SubagentEvent(
                task_tool_call_id=current_tool_call_id,
                event=msg,
            )
            super_wire.soul_side.send(event)

        async def _ui_loop_fn(wire: Wire) -> None:
            wire_ui = wire.ui_side(merge=True)
            while True:
                msg = await wire_ui.receive()
                _super_wire_send(msg)

        resolved_session_id = dmail.tape_service.resolve_session_id(
            requested=params.session,
            current_session_id=dmail.session_id,
        )
        workspace = Path(str(dmail.state.get("_runtime_workspace", self._runtime.session.work_dir)))
        tape_name = dmail.tape_service.session_tape_name(
            resolved_session_id,
            workspace,
        )
        merge_back = not resolved_session_id.startswith("temp/")
        context = Context(
            tape_service=dmail.tape_service,
            tape_name=tape_name,
        )
        llm_override = self._build_llm_override(
            agent,
            model_name=params.model,
            session_id=resolved_session_id,
        )
        soul = KimiSoul(
            agent,
            context=context,
            session_id=resolved_session_id,
            runtime_state=self._build_subagent_state(
                agent=agent,
                dmail=dmail,
                params=params,
                session_id=resolved_session_id,
            ),
            llm_override=llm_override,
        )

        async with dmail.tape_service.fork_tape(tape_name, merge_back=merge_back):
            await context.restore()
            try:
                await run_soul(soul, params.prompt, _ui_loop_fn, asyncio.Event())
            except MaxStepsReached as e:
                return ToolError(
                    message=(
                        f"Max steps {e.n_steps} reached when running subagent. "
                        "Please try splitting the task into smaller subtasks."
                    ),
                    brief="Max steps reached",
                )

            _error_msg = (
                "The subagent seemed not to run properly. Maybe you have to do the task yourself."
            )

            # Check if the subagent context is valid
            if len(context.history) == 0 or context.history[-1].role != "assistant":
                return ToolError(message=_error_msg, brief="Failed to run subagent")

            final_response = context.history[-1].extract_text(sep="\n")

            # Check if response is too brief, if so, run again with continuation prompt
            n_attempts_remaining = MAX_CONTINUE_ATTEMPTS
            if len(final_response) < 200 and n_attempts_remaining > 0:
                await run_soul(soul, CONTINUE_PROMPT, _ui_loop_fn, asyncio.Event())

                if len(context.history) == 0 or context.history[-1].role != "assistant":
                    return ToolError(message=_error_msg, brief="Failed to run subagent")
                final_response = context.history[-1].extract_text(sep="\n")

            return ToolOk(output=final_response)
