"""Wire JSON-RPC message helpers for channel runner.

Thin wrappers around ``kimi_cli.wire.jsonrpc`` models, returning
JSON strings ready to write to worker stdin.
"""

from __future__ import annotations

from uuid import uuid4

from kimi_cli.wire.jsonrpc import (
    ClientInfo,
    JSONRPCCancelMessage,
    JSONRPCInitializeMessage,
    JSONRPCPromptMessage,
)


def build_prompt_message(prompt_id: str, user_input: str) -> str:
    """Build a JSON-RPC prompt message string ready to write to worker stdin."""
    return JSONRPCPromptMessage(
        id=prompt_id,
        params=JSONRPCPromptMessage.Params(user_input=user_input),
    ).model_dump_json()


def build_cancel_message(prompt_id: str) -> str:
    """Build a JSON-RPC cancel message string."""
    return JSONRPCCancelMessage(id=prompt_id).model_dump_json()


def build_initialize_message() -> tuple[str, str]:
    """Build a JSON-RPC initialize message string.

    Returns:
        (message_id, message_json) tuple.
    """
    msg_id = str(uuid4())
    msg = JSONRPCInitializeMessage(
        id=msg_id,
        params=JSONRPCInitializeMessage.Params(
            protocol_version="1.0",
            client=ClientInfo(name="kimi-channel", version="1.0"),
        ),
    ).model_dump_json(exclude_none=True)
    return msg_id, msg
