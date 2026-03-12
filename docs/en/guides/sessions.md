# Sessions and Context

Kimi Code CLI automatically saves session state so you can continue work in the same workspace at any time. The current session model is tape-based: runtime context is restored from the active append-only tape instead of the old linear `context.jsonl` model.

## Session resuming

By default, Kimi Code CLI reuses the stable session identity for the current workspace and entrypoint instead of creating a new UUID session every time. Shell, print, Wire, and ACP each resolve their own stable default session identity and map it to the active `tape`.

**Reuse the default session**

Start Kimi Code CLI normally to reopen the default session:

```sh
kimi
```

If you start in print mode or Wire mode, the CLI still reuses that entrypoint's own stable default session instead of silently creating a temporary session.

Helper runs such as `/init` reuse the same tape runtime as well, but they explicitly
run under `temp/...` sessions so they do not pollute the current active session.

**Create a fresh session explicitly**

If you want to keep the current session and start a new `tape`, use `--new-session`:

```sh
kimi --new-session
```

**Switch to a specific session**

Use the `--session` flag to switch to a session with a specific ID:

```sh
kimi --session abc123
```

**Switch sessions during runtime**

Enter `/sessions` (or `/resume`) to view all sessions in the current working directory, and use arrow keys to select the session you want to switch to:

```text
/sessions
```

The list shows each session's title and last update time, helping you find the conversation you want to continue.

**Startup replay**

When you reopen an existing session, Kimi Code CLI replays recent user turns so you can quickly recover the working context. Replay comes from `wire.jsonl`, while the actual prompt context is reconstructed from the active tape.

## Tapes, reset, and handoff

Persistent session context now lives in the global `tapes/` store. Each session maps to a stable `tape_name`, which points to a dedicated JSONL file containing user messages, assistant messages, tool results, anchors, and runtime events.

If you want to mark a new context boundary without deleting history, use `/handoff`:

```text
/handoff
/handoff release-summary
/handoff release-summary {"summary":"Keep this conclusion"}
```

`/handoff` appends a new anchor to the active tape. It does not rewrite history. If you pass plain text after the name, the command stores it as `summary` in the anchor `state`.

If you want to reset the active tape to a fresh starting point, use `/reset`:

```text
/reset
/reset --archive
```

`/reset` clears the active tape and immediately creates a new bootstrap anchor. With `--archive`, the previous tape is first copied into `tape-archives/`.

## Querying and compacting context

You can inspect the active tape directly:

```text
/tape:info
/tape:anchors
/tape:search build failure
```

- `/tape:info`: Show the current tape name, entry count, anchor count, latest anchor, and entries since the latest anchor.
- `/tape:anchors`: List visible anchors in the current tape.
- `/tape:search`: Query the current tape using Bub-compatible matching: case-insensitive substring search first, then optional `rapidfuzz` fuzzy matching.

As conversations grow, use `/handoff` to create a new anchor boundary explicitly, or `/reset` to start a fresh tape. The CLI no longer provides `/compact` and no longer auto-compacts context.

::: tip
The status bar shows current context usage (`context: xx%`), which helps you decide when to use `/handoff` or `/reset`.
:::
