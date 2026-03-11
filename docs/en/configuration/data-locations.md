# Data Locations

Kimi Code CLI stores all data in the `~/.kimi/` directory under the user's home directory. This page describes the locations and purposes of various data files.

::: tip
You can customize the share directory path by setting the `KIMI_SHARE_DIR` environment variable. See [Environment Variables](./env-vars.md#kimi-share-dir) for details.

Note: `KIMI_SHARE_DIR` only affects the storage location of the runtime data listed above, not the [Agent Skills](../customization/skills.md) search paths. Skills, as cross-tool shared capability extensions, are a different type of data from application runtime data.
:::

## Directory structure

```
~/.kimi/
├── config.toml           # Main configuration file
├── kimi.json             # Metadata
├── mcp.json              # MCP server configuration
├── credentials/          # OAuth credentials
│   └── <provider>.json
├── sessions/             # Session data
│   └── <work-dir-hash>/
│       └── <session-id>/
│           └── wire.jsonl
├── tapes/                # Global tape store
│   └── <workspace-hash>__<session-hash>.jsonl
├── tape-archives/        # Archives from `/reset --archive`
│   └── <tape-name>.jsonl.<timestamp>.bak
├── user-history/         # Input history
│   └── <work-dir-hash>.jsonl
└── logs/                 # Logs
    └── kimi.log
```

## Configuration and metadata

### `config.toml`

Main configuration file, stores providers, models, services, and runtime parameters. See [Config Files](./config-files.md) for details.

You can specify a configuration file at a different location with the `--config-file` flag.

### `kimi.json`

Metadata file, stores Kimi Code CLI's runtime state, including:

- `work_dirs`: List of working directories and their last used session IDs
- `thinking`: Whether thinking mode was enabled in the last session

This file is automatically managed by Kimi Code CLI and typically doesn't need manual editing.

### `mcp.json`

MCP server configuration file, stores MCP servers added via the `kimi mcp add` command. See [MCP](../customization/mcp.md) for details.

Example structure:

```json
{
  "mcpServers": {
    "context7": {
      "url": "https://mcp.context7.com/mcp",
      "transport": "http",
      "headers": {
        "CONTEXT7_API_KEY": "ctx7sk-xxx"
      }
    }
  }
}
```

## Credentials

OAuth credentials are stored in the `~/.kimi/credentials/` directory. After logging in to your Kimi account via `/login`, OAuth tokens are saved in this directory.

Files in this directory have permissions set to read/write for the current user only (600) to protect sensitive information.

## Session data

Session storage is now split into two layers:

- `sessions/`: session directories grouped by working directory and session ID, mainly storing `wire.jsonl`
- `tapes/`: the global append-only tape store, which is now the real source of prompt context

### `wire.jsonl`

`wire.jsonl` still lives under `~/.kimi/sessions/<work-dir-hash>/<session-id>/`. It stores Wire events in JSON Lines (JSONL) format and is mainly used for:

- startup replay
- deriving session titles
- replaying recent turns in the Web UI and other frontends

### `tapes/<workspace-hash>__<session-hash>.jsonl`

The active tape file lives under `~/.kimi/tapes/`. Its filename is the stable `tape_name` derived from the workspace path and session ID.

This is now the only persistent source of prompt context. The file records entries such as:

- `message`
- `tool_call`
- `tool_result`
- `anchor`
- `event`

When Kimi Code CLI resumes a session, it rebuilds prompt context from the active tape instead of relying on the old `context.jsonl`.

### `tape-archives/`

When you run `/reset --archive`, Kimi Code CLI first copies the previous active tape into `~/.kimi/tape-archives/`, then resets the current tape and writes a new bootstrap anchor.

::: warning Note
The current release no longer uses `context.jsonl` as the primary context storage format and does not preserve the old checkpoint / revert semantics.
:::

## Input history

User input history is stored in the `~/.kimi/user-history/` directory. Each working directory corresponds to a `.jsonl` file named with the path's MD5 hash.

Input history is used for history browsing (up/down arrow keys) and search (Ctrl-R) in shell mode.

## Logs

Runtime logs are stored in `~/.kimi/logs/kimi.log`. Default log level is INFO, use the `--debug` flag to enable TRACE level.

Log files are used for troubleshooting. When reporting bugs, please include relevant log content.

## Cleaning data

Deleting the share directory (default `~/.kimi/`, or the path specified by `KIMI_SHARE_DIR`) completely clears all Kimi Code CLI data, including configuration, sessions, and history.

To clean only specific data:

| Need | Action |
| --- | --- |
| Reset configuration | Delete `~/.kimi/config.toml` |
| Clear all sessions | Delete `~/.kimi/sessions/` directory |
| Clear sessions for specific working directory | Use `/sessions` in shell mode to view and delete |
| Clear input history | Delete `~/.kimi/user-history/` directory |
| Clear logs | Delete `~/.kimi/logs/` directory |
| Clear MCP configuration | Delete `~/.kimi/mcp.json` or use `kimi mcp remove` |
| Clear login credentials | Delete `~/.kimi/credentials/` directory or use `/logout` |
