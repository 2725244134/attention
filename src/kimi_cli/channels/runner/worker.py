"""Worker module for running KimiCLI in a channel subprocess.

Aligned with ``kimi_cli.web.runner.worker``: this module is the entry point
for the subprocess that runs KimiCLI in wire mode for a channel session.

Usage:
    python -m kimi_cli.channels.runner.worker <session_key>
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

from loguru import logger

from kimi_cli.app import KimiCLI, enable_logging
from kimi_cli.cli.mcp import get_global_mcp_config_file
from kimi_cli.exception import MCPConfigError
from kimi_cli.session import Session


async def run_worker(session_key: str) -> None:
    """Run the KimiCLI worker for a channel session."""
    from kaos.path import KaosPath

    work_dir = KaosPath.cwd()

    # Find or create session by key
    session = await Session.find(work_dir, session_key)
    if session is None:
        session = await Session.create(work_dir, session_key)

    # Load default MCP config file if it exists
    default_mcp_file = get_global_mcp_config_file()
    mcp_configs: list[dict[str, Any]] = []
    if default_mcp_file.exists():
        raw = default_mcp_file.read_text(encoding="utf-8")
        try:
            mcp_configs = [json.loads(raw)]
        except json.JSONDecodeError:
            logger.warning(
                "Invalid JSON in MCP config file: {path}",
                path=default_mcp_file,
            )

    # Create KimiCLI instance
    try:
        kimi_cli = await KimiCLI.create(session, yolo=True, mcp_configs=mcp_configs or None)
    except MCPConfigError as exc:
        logger.warning(
            "Invalid MCP config in {path}: {error}. Starting without MCP.",
            path=default_mcp_file,
            error=exc,
        )
        kimi_cli = await KimiCLI.create(session, yolo=True, mcp_configs=None)

    # Run in wire stdio mode
    await kimi_cli.run_wire_stdio()


def main() -> None:
    """Entry point for the worker subprocess."""
    if len(sys.argv) < 2:
        print(
            "Usage: python -m kimi_cli.channels.runner.worker <session_key>",
            file=sys.stderr,
        )
        sys.exit(1)

    session_key = sys.argv[1]

    enable_logging(debug=False)
    asyncio.run(run_worker(session_key))


if __name__ == "__main__":
    main()
