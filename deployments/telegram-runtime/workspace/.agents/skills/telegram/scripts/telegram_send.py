#!/usr/bin/env python3
"""Send outbound Telegram actions via the Bot HTTP API."""

from __future__ import annotations

import argparse
import json
import os
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import httpx


def _resolve_token(explicit_token: str | None) -> str:
    token = explicit_token or os.environ.get("KIMI_TELEGRAM_TOKEN") or os.environ.get(
        "TELEGRAM_BOT_TOKEN"
    )
    if not token:
        raise SystemExit("Missing Telegram bot token. Set KIMI_TELEGRAM_TOKEN.")
    return token


def _call_api(
    *,
    token: str,
    method: str,
    data: dict[str, Any],
    files: dict[str, tuple[str, Any, str]] | None = None,
) -> dict[str, Any]:
    url = f"https://api.telegram.org/bot{token}/{method}"
    with httpx.Client(timeout=30.0) as client:
        response = client.post(url, data=data, files=files)
    try:
        payload = response.json()
    except ValueError as err:
        response.raise_for_status()
        raise AssertionError("unreachable") from err
    if not payload.get("ok"):
        raise SystemExit(json.dumps(payload, ensure_ascii=False))
    return payload


def _maybe_attach_file(
    stack: ExitStack,
    *,
    field: str,
    value: str,
) -> tuple[dict[str, Any], dict[str, tuple[str, Any, str]] | None]:
    path = Path(value).expanduser()
    if not path.is_file():
        return {field: value}, None
    handle = stack.enter_context(path.open("rb"))
    return {}, {field: (path.name, handle, "application/octet-stream")}


def _send_text(args: argparse.Namespace) -> dict[str, Any]:
    payload: dict[str, Any] = {"chat_id": args.chat_id, "text": args.text}
    if args.reply_to_message_id is not None:
        payload["reply_to_message_id"] = args.reply_to_message_id
    if args.parse_mode is not None:
        payload["parse_mode"] = args.parse_mode
    if args.disable_web_page_preview:
        payload["link_preview_options"] = json.dumps({"is_disabled": True})
    return _call_api(token=_resolve_token(args.token), method="sendMessage", data=payload)


def _send_photo(args: argparse.Namespace) -> dict[str, Any]:
    payload: dict[str, Any] = {"chat_id": args.chat_id}
    if args.caption is not None:
        payload["caption"] = args.caption
    if args.reply_to_message_id is not None:
        payload["reply_to_message_id"] = args.reply_to_message_id
    if args.parse_mode is not None:
        payload["parse_mode"] = args.parse_mode
    with ExitStack() as stack:
        extra_payload, files = _maybe_attach_file(stack, field="photo", value=args.photo)
        payload.update(extra_payload)
        return _call_api(
            token=_resolve_token(args.token),
            method="sendPhoto",
            data=payload,
            files=files,
        )


def _send_sticker(args: argparse.Namespace) -> dict[str, Any]:
    payload: dict[str, Any] = {"chat_id": args.chat_id}
    if args.reply_to_message_id is not None:
        payload["reply_to_message_id"] = args.reply_to_message_id
    with ExitStack() as stack:
        extra_payload, files = _maybe_attach_file(stack, field="sticker", value=args.sticker)
        payload.update(extra_payload)
        return _call_api(
            token=_resolve_token(args.token),
            method="sendSticker",
            data=payload,
            files=files,
        )


def _edit_text(args: argparse.Namespace) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "chat_id": args.chat_id,
        "message_id": args.message_id,
        "text": args.text,
    }
    if args.parse_mode is not None:
        payload["parse_mode"] = args.parse_mode
    return _call_api(token=_resolve_token(args.token), method="editMessageText", data=payload)


def _send_message_draft(args: argparse.Namespace) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "chat_id": args.chat_id,
        "draft_id": args.draft_id,
        "text": args.text,
    }
    if args.parse_mode is not None:
        payload["parse_mode"] = args.parse_mode
    if args.disable_web_page_preview:
        payload["link_preview_options"] = json.dumps({"is_disabled": True})
    return _call_api(token=_resolve_token(args.token), method="sendMessageDraft", data=payload)


def _send_chat_action(args: argparse.Namespace) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "chat_id": args.chat_id,
        "action": args.action,
    }
    return _call_api(token=_resolve_token(args.token), method="sendChatAction", data=payload)


def _set_reaction(args: argparse.Namespace) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "chat_id": args.chat_id,
        "message_id": args.message_id,
        "reaction": json.dumps([{"type": "emoji", "emoji": args.emoji}], ensure_ascii=False),
    }
    if args.is_big:
        payload["is_big"] = "true"
    return _call_api(token=_resolve_token(args.token), method="setMessageReaction", data=payload)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--token", help="Telegram bot token. Defaults to KIMI_TELEGRAM_TOKEN.")

    subparsers = parser.add_subparsers(dest="command", required=True)

    send_text = subparsers.add_parser("send-text", help="Send a text message.")
    send_text.add_argument("--chat-id", required=True)
    send_text.add_argument("--text", required=True)
    send_text.add_argument("--reply-to-message-id", type=int)
    send_text.add_argument("--parse-mode")
    send_text.add_argument("--disable-web-page-preview", action="store_true")
    send_text.set_defaults(func=_send_text)

    send_photo = subparsers.add_parser("send-photo", help="Send a photo by path, URL, or file_id.")
    send_photo.add_argument("--chat-id", required=True)
    send_photo.add_argument("--photo", required=True)
    send_photo.add_argument("--caption")
    send_photo.add_argument("--reply-to-message-id", type=int)
    send_photo.add_argument("--parse-mode")
    send_photo.set_defaults(func=_send_photo)

    send_sticker = subparsers.add_parser("send-sticker", help="Send a sticker by path or file_id.")
    send_sticker.add_argument("--chat-id", required=True)
    send_sticker.add_argument("--sticker", required=True)
    send_sticker.add_argument("--reply-to-message-id", type=int)
    send_sticker.set_defaults(func=_send_sticker)

    edit_text = subparsers.add_parser("edit-text", help="Edit a previously sent text message.")
    edit_text.add_argument("--chat-id", required=True)
    edit_text.add_argument("--message-id", type=int, required=True)
    edit_text.add_argument("--text", required=True)
    edit_text.add_argument("--parse-mode")
    edit_text.set_defaults(func=_edit_text)

    send_message_draft = subparsers.add_parser(
        "send-message-draft",
        help="Stream or update a partial draft message in a private chat.",
    )
    send_message_draft.add_argument("--chat-id", required=True)
    send_message_draft.add_argument("--draft-id", type=int, required=True)
    send_message_draft.add_argument("--text", required=True)
    send_message_draft.add_argument("--parse-mode")
    send_message_draft.add_argument("--disable-web-page-preview", action="store_true")
    send_message_draft.set_defaults(func=_send_message_draft)

    send_chat_action = subparsers.add_parser("send-chat-action", help="Send a chat action (e.g. typing).")
    send_chat_action.add_argument("--chat-id", required=True)
    send_chat_action.add_argument("--action", default="typing", help="Action type, e.g. typing, upload_photo, etc.")
    send_chat_action.set_defaults(func=_send_chat_action)

    set_reaction = subparsers.add_parser("set-reaction", help="Set a reaction on a message.")
    set_reaction.add_argument("--chat-id", required=True)
    set_reaction.add_argument("--message-id", type=int, required=True)
    set_reaction.add_argument("--emoji", required=True)
    set_reaction.add_argument("--is-big", action="store_true")
    set_reaction.set_defaults(func=_set_reaction)

    return parser


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    payload = args.func(args)
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
