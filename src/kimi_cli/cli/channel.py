"""Channel subcommand for Kimi Code CLI."""

from __future__ import annotations

from typing import Annotated

import typer

cli = typer.Typer(help="Run Kimi Code CLI channel server.")


@cli.callback(invoke_without_command=True)
def channel(
    ctx: typer.Context,
    debug: Annotated[
        bool,
        typer.Option("--debug", help="Log debug information."),
    ] = False,
) -> None:
    """Start all enabled channels (Telegram, etc.)."""
    from kimi_cli.channels.app import run_channel_server

    run_channel_server(debug=debug)
