#!/usr/bin/env python3
"""Keep sending 'typing' action to a Telegram chat until killed.

Usage:
    python keep_typing.py --chat-id 123 &
    TYPING_PID=$!
    # ... do work ...
    kill $TYPING_PID
"""
import argparse
import os
import time

import httpx


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chat-id", required=True)
    parser.add_argument("--interval", type=float, default=4.0,
                        help="Seconds between typing actions (default: 4)")
    parser.add_argument("--token", help="Bot token. Defaults to KIMI_TELEGRAM_TOKEN.")
    args = parser.parse_args()

    token = args.token or os.environ.get("KIMI_TELEGRAM_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("Missing Telegram bot token. Set KIMI_TELEGRAM_TOKEN.")

    url = f"https://api.telegram.org/bot{token}/sendChatAction"

    while True:
        try:
            httpx.post(url, data={"chat_id": args.chat_id, "action": "typing"}, timeout=10)
        except Exception:
            pass
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
