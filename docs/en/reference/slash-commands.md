# Slash Commands

Slash commands are built-in commands for Kimi Code CLI, used to control sessions, configuration, and debugging. Enter a command starting with `/` in the input box to trigger.

::: tip Shell mode
Some slash commands are also available in shell mode, including `/help`, `/exit`, `/version`, `/changelog`, and `/feedback`.
:::

## Help and info

### `/help`

Display help information. Shows keyboard shortcuts, all available slash commands, and loaded skills in a fullscreen pager. Press `q` to exit.

Aliases: `/h`, `/?`

### `/version`

Display Kimi Code CLI version number.

### `/changelog`

Display the changelog for recent versions.

Alias: `/release-notes`

### `/feedback`

Open the GitHub Issues page to submit feedback.

## Account and configuration

### `/login`

Log in or configure an API platform. After execution, first select a platform:

- **Kimi Code**: Automatically opens a browser for OAuth authorization
- **Other platforms**: Enter an API key, then select an available model

After configuration, settings are automatically saved to `~/.kimi/config.toml` and reloaded. See [Providers](../configuration/providers.md) for details.

Alias: `/setup`

::: tip
This command is only available when using the default configuration file. If a configuration was specified via `--config` or `--config-file`, this command cannot be used.
:::

### `/logout`

Log out from the current platform. This clears stored credentials and removes related configuration from the config file. After logout, Kimi Code CLI will automatically reload the configuration.

### `/model`

Switch models and thinking mode.

This command first refreshes the available models list from the API platform. When called without arguments, displays an interactive selection interface where you first select a model, then choose whether to enable thinking mode (if the model supports it).

After selection, Kimi Code CLI will automatically update the configuration file and reload.

::: tip
This command is only available when using the default configuration file. If a configuration was specified via `--config` or `--config-file`, this command cannot be used.
:::

### `/reload`

Reload the configuration file without exiting Kimi Code CLI.

### `/debug`

Display debug information for the active tape, including:
- Current tape name and file path
- Number of restored prompt messages and tokens
- Complete prompt message history

Debug information is displayed in a pager, press `q` to exit.

### `/usage`

Display API usage and quota information, showing quota usage with progress bars and remaining percentages.

Aliases: `/status`

::: tip
This command only works with the Kimi Code platform.
:::

### `/mcp`

Display currently connected MCP servers and loaded tools. See [Model Context Protocol](../customization/mcp.md) for details.

Output includes:
- Server connection status (green indicates connected)
- List of tools provided by each server

## Session management

### `/sessions`

List all sessions in the current working directory, allowing switching to other sessions.

Alias: `/resume`

Use arrow keys to select a session, press `Enter` to confirm switch, press `Ctrl-C` to cancel.

### `/reset`

Reset the active tape and immediately create a new bootstrap anchor.

You can pass `--archive` to archive the previous tape into `tape-archives/` before the reset happens.

::: info
`/reset` is now a tape-native operation. It no longer rewrites the old `context.jsonl` or checkpoint state.
:::

### `/handoff`

Append a new anchor to the active tape so you can explicitly cut a new context boundary.

Examples:

```text
/handoff
/handoff release-summary
/handoff release-summary {"summary":"Keep this conclusion"}
```

If you pass plain text after the name, Kimi Code CLI stores it as `summary` in the anchor `state`. If you pass a JSON object, that object is persisted as the anchor `state`.

When context approaches the model limit, Kimi Code CLI no longer auto-compacts history. Use `/handoff` to create a new anchor boundary explicitly, or `/reset` to start a fresh tape.

### `/tape:info`

Show a summary of the active tape, including:
- Tape name
- Entry count
- Anchor count
- Latest anchor
- Entries since the latest anchor
- Most recent recorded token usage

### `/tape:anchors`

List visible anchors in the active tape together with their `state`.

### `/tape:search`

Query entries in the active tape:

```text
/tape:search build failure
```

Matching follows the Bub-compatible strategy: case-insensitive substring search first, then optional `rapidfuzz` fuzzy matching.

## Skills

### `/skill:<name>`

Load a specific skill, sending the `SKILL.md` content to the Agent as a prompt. This command works for both standard skills and flow skills.

For example:

- `/skill:code-style`: Load code style guidelines
- `/skill:pptx`: Load PPT creation workflow
- `/skill:git-commits fix user login issue`: Load the skill with an additional task description

You can append additional text after the command, which will be added to the skill prompt. See [Agent Skills](../customization/skills.md) for details.

::: tip
Flow skills can also be invoked via `/skill:<name>`, which loads the content as a standard skill without automatically executing the flow. To execute the flow, use `/flow:<name>` instead.
:::

### `/flow:<name>`

Execute a specific flow skill. Flow skills embed an Agent Flow diagram in `SKILL.md`. After execution, the Agent will start from the `BEGIN` node and process each node according to the flow diagram definition until reaching the `END` node.

For example:

- `/flow:code-review`: Execute code review workflow
- `/flow:release`: Execute release workflow

::: tip
Flow skills can also be invoked via `/skill:<name>`, which loads the content as a standard skill without automatically executing the flow.
:::

See [Agent Skills](../customization/skills.md#flow-skills) for details.

## Others

### `/init`

Analyze the current project and generate an `AGENTS.md` file.

This command starts a `temp/...` helper session on the shared tape runtime to analyze
the codebase structure and generate a project description document. The helper run
does not merge back into the current active session, so it keeps the main context clean.

### `/yolo`

Toggle YOLO mode. When enabled, all operations are automatically approved and a yellow YOLO badge appears in the status bar; enter the command again to disable.

::: warning Note
YOLO mode skips all confirmations. Make sure you understand the potential risks.
:::

## Command completion

After typing `/` in the input box, a list of available commands is automatically displayed. Continue typing to filter commands with fuzzy matching support, press Enter to select.

For example, typing `/ses` will match `/sessions`, and `/clog` will match `/changelog`. Command aliases are also supported, such as typing `/h` to match `/help`.
