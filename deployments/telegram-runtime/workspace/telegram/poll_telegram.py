#!/usr/bin/env python3
"""Minimal Telegram long-poll driver for the one-shot runtime."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import httpx

STATE_PATH = Path(__file__).with_name("state.json")


def _resolve_token() -> str:
    token = os.environ.get("KIMI_TELEGRAM_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("Missing Telegram bot token. Set KIMI_TELEGRAM_TOKEN.")
    return token


def _load_state() -> dict[str, Any]:
    if not STATE_PATH.exists():
        return {"offset": 0}
    return json.loads(STATE_PATH.read_text(encoding="utf-8"))


def _save_state(state: dict[str, Any]) -> None:
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _telegram_api(token: str, method: str, payload: dict[str, Any]) -> Any:
    url = f"https://api.telegram.org/bot{token}/{method}"
    with httpx.Client(timeout=35.0) as client:
        response = client.post(url, data=payload)
    response.raise_for_status()
    data = response.json()
    if not data.get("ok"):
        raise SystemExit(json.dumps(data, ensure_ascii=False))
    return data["result"]


def _extract_message(update: dict[str, Any]) -> dict[str, str] | None:
    message = update.get("message") or update.get("edited_message")
    if not isinstance(message, dict):
        return None

    sender = message.get("from") or {}
    if sender.get("is_bot"):
        return None

    text = message.get("text") or message.get("caption")
    if not text:
        return None

    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    if chat_id is None:
        return None

    sender_id = sender.get("id")
    return {
        "chat_id": str(chat_id),
        "sender_id": "" if sender_id is None else str(sender_id),
        "text": str(text).strip(),
    }


def _invoke_kimi(message: dict[str, str]) -> None:
    prompt = "\n".join(
        [
            "Remote Telegram context:",
            f"- session_id: telegram--{message['chat_id']}",
            "- transport: telegram",
            f"- chat_id: {message['chat_id']}",
            f"- sender_id: {message['sender_id']}",
            "- This turn was triggered by an external Telegram driver.",
            "- If you need to reply to Telegram, use the telegram skill/API instead of "
            "only printing a CLI response.",
            "",
            "User message:",
            message["text"],
        ]
    )
    command = [
        os.environ.get("KIMI_EXEC_BIN", "kimi"),
        "--print",
        "--quiet",
        "--agent-file",
        os.environ.get("KIMI_AGENT_FILE", "/workspace/agent.yaml"),
        "--session",
        f"telegram--{message['chat_id']}",
        "--max-steps-per-turn",
        os.environ.get("KIMI_MAX_STEPS", "3"),
    ]
    command.extend(["--prompt", prompt])
    subprocess.run(command, check=True, cwd="/workspace")


def run_once() -> None:
    token = _resolve_token()
    state = _load_state()
    offset = int(state.get("offset", 0))

    updates = _telegram_api(
        token,
        "getUpdates",
        {
            "offset": str(offset),
            "timeout": "30",
            "allowed_updates": json.dumps(["message", "edited_message"]),
        },
    )

    for update in updates:
        update_id = int(update["update_id"])
        state["offset"] = update_id + 1
        message = _extract_message(update)
        if message is None:
            continue
        if not message["text"]:
            continue
        _invoke_kimi(message)

    _save_state(state)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Run a single polling cycle.")
    parser.parse_args()
    run_once()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
