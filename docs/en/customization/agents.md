# Agents and Task Runs

An agent defines the AI's behavior, including system prompts and available tools. You can use built-in agents or create custom agents. The current model no longer supports declaring fixed or dynamic subagent types in agent files. Instead, the `Task` tool reruns the current agent on another session.

## Built-in agents

Kimi Code CLI provides two built-in agents. You can select one at startup with the `--agent` flag:

```sh
kimi --agent okabe
```

### `default`

The default agent, suitable for general use. Enabled tools:

`Task`, `SetTodoList`, `Shell`, `ReadFile`, `ReadMediaFile`, `Glob`, `Grep`, `WriteFile`, `StrReplaceFile`, `SearchWeb`, `FetchURL`, `tape_info`, `tape_search`, `tape_handoff`, `tape_reset`

Note: the names above are agent tool names. CLI slash commands remain `/tape:info`, `/tape:anchors`, `/tape:search`, and related `/tape:*` forms.

### `okabe`

An experimental agent for trying prompt and tool changes. It currently keeps the same toolset as `default`.

## Custom agent files

Agents are defined in YAML format. Load a custom agent with the `--agent-file` flag:

```sh
kimi --agent-file /path/to/my-agent.yaml
```

**Basic structure**

```yaml
version: 1
agent:
  name: my-agent
  system_prompt_path: ./system.md
  tools:
    - "kimi_cli.tools.shell:Shell"
    - "kimi_cli.tools.file:ReadFile"
    - "kimi_cli.tools.file:WriteFile"
```

**Inheritance and overrides**

Use `extend` to inherit another agent's configuration and only override what you need to change:

```yaml
version: 1
agent:
  extend: default  # Inherit from default agent
  system_prompt_path: ./my-prompt.md  # Override system prompt
  exclude_tools:  # Exclude certain tools
    - "kimi_cli.tools.web:SearchWeb"
    - "kimi_cli.tools.web:FetchURL"
```

`extend: default` inherits from the built-in default agent. You can also specify a relative path to inherit from another agent file.

**Configuration fields**

| Field | Description | Required |
|-------|-------------|----------|
| `extend` | Agent to inherit from, can be `default` or a relative path | No |
| `name` | Agent name | Yes (optional when inheriting) |
| `system_prompt_path` | System prompt file path, relative to agent file | Yes (optional when inheriting) |
| `system_prompt_args` | Custom arguments passed to system prompt, merged when inheriting | No |
| `tools` | Tool list, format is `module:ClassName` | Yes (optional when inheriting) |
| `exclude_tools` | Tools to exclude | No |
## System prompt built-in parameters

The system prompt file is a Markdown template that can use `${VAR}` syntax to reference variables. Built-in variables include:

| Variable | Description |
|----------|-------------|
| `${KIMI_NOW}` | Current time (ISO format) |
| `${KIMI_WORK_DIR}` | Working directory path |
| `${KIMI_WORK_DIR_LS}` | Working directory file list |
| `${KIMI_AGENTS_MD}` | AGENTS.md file content (if exists) |
| `${KIMI_SKILLS}` | Loaded skills list |

You can also define custom parameters via `system_prompt_args`:

```yaml
agent:
  system_prompt_args:
    MY_VAR: "custom value"
```

Then use `${MY_VAR}` in the prompt.

**System prompt example**

```markdown
# My Agent

You are a helpful assistant. Current time: ${KIMI_NOW}.

Working directory: ${KIMI_WORK_DIR}

${MY_VAR}
```

## How `Task` runs

`Task` keeps the public Kimi tool name, but its runtime semantics now match Bub's
`subagent`:

- It does not select another fixed or dynamic subagent type from the agent file.
- It reads the current running agent and reruns that same agent on a new or inherited session.
- Per-run behavior is controlled entirely by invocation-time parameters.

The session semantics are:

- `session="temp"` (default): run in an isolated disposable session/tape without merge-back.
- `session="inherit"`: reuse the current active session and run inside a fork scope of the
  same tape, merging new entries back on completion.
- `session="<custom>"`: use the provided stable session ID and its dedicated persistent tape.

`Task` also accepts these runtime controls:

- `model`: optional model override for this run only
- `allowed_tools`: optional tool allowlist for this run only
- `allowed_skills`: optional skill allowlist for this run only

This model keeps the system simpler:

- No separate subagent type hierarchy to maintain
- Subagent isolation uses the same tape, session, and fork runtime as the main flow
- One-off behavior is controlled by parameters instead of extra long-lived config

## Built-in tools list

The following are all built-in tools in Kimi Code CLI.

### `Task`

- **Path**: `kimi_cli.tools.multiagent:Task`
- **Description**: Spawn a subagent run to perform a specific task. The tool keeps the public Kimi name `Task`, but its runtime behavior follows Bub's `subagent` model: it reruns the current agent in a new or inherited session instead of selecting a separate predefined subagent type.

| Parameter | Type | Description |
|-----------|------|-------------|
| `prompt` | string | Detailed task description |
| `session` | string | Session strategy: `temp`, `inherit`, or a custom session ID |
| `model` | string | Optional model override for this run |
| `allowed_tools` | array | Optional tool allowlist for this run |
| `allowed_skills` | array | Optional skill allowlist for this run |

### `SetTodoList`

- **Path**: `kimi_cli.tools.todo:SetTodoList`
- **Description**: Manage todo list, track task progress

| Parameter | Type | Description |
|-----------|------|-------------|
| `todos` | array | Todo list items |
| `todos[].title` | string | Todo item title |
| `todos[].status` | string | Status: `pending`, `in_progress`, `done` |

### `Shell`

- **Path**: `kimi_cli.tools.shell:Shell`
- **Description**: Execute shell commands. Requires user approval. Uses the appropriate shell for the OS (bash/zsh on Unix, PowerShell on Windows).

| Parameter | Type | Description |
|-----------|------|-------------|
| `command` | string | Command to execute |
| `timeout` | int | Timeout in seconds, default 60, max 300 |

### `ReadFile`

- **Path**: `kimi_cli.tools.file:ReadFile`
- **Description**: Read text file content. Max 1000 lines per read, max 2000 characters per line. Files outside working directory require absolute paths.

| Parameter | Type | Description |
|-----------|------|-------------|
| `path` | string | File path |
| `line_offset` | int | Starting line number, default 1 |
| `n_lines` | int | Number of lines to read, default/max 1000 |

### `ReadMediaFile`

- **Path**: `kimi_cli.tools.file:ReadMediaFile`
- **Description**: Read image or video files. Max file size 100MB. Only available when the model supports image/video input. Files outside working directory require absolute paths.

| Parameter | Type | Description |
|-----------|------|-------------|
| `path` | string | File path |

### `Glob`

- **Path**: `kimi_cli.tools.file:Glob`
- **Description**: Match files and directories by pattern. Returns max 1000 matches, patterns starting with `**` not allowed.

| Parameter | Type | Description |
|-----------|------|-------------|
| `pattern` | string | Glob pattern (e.g., `*.py`, `src/**/*.ts`) |
| `directory` | string | Search directory, defaults to working directory |
| `include_dirs` | bool | Include directories, default true |

### `Grep`

- **Path**: `kimi_cli.tools.file:Grep`
- **Description**: Search file content with regular expressions, based on ripgrep

| Parameter | Type | Description |
|-----------|------|-------------|
| `pattern` | string | Regular expression pattern |
| `path` | string | Search path, defaults to current directory |
| `glob` | string | File filter (e.g., `*.js`) |
| `type` | string | File type (e.g., `py`, `js`, `go`) |
| `output_mode` | string | Output mode: `files_with_matches` (default), `content`, `count_matches` |
| `-B` | int | Show N lines before match |
| `-A` | int | Show N lines after match |
| `-C` | int | Show N lines before and after match |
| `-n` | bool | Show line numbers |
| `-i` | bool | Case insensitive |
| `multiline` | bool | Enable multiline matching |
| `head_limit` | int | Limit output lines |

### `WriteFile`

- **Path**: `kimi_cli.tools.file:WriteFile`
- **Description**: Write files. Requires user approval. Absolute paths are required when writing files outside the working directory.

| Parameter | Type | Description |
|-----------|------|-------------|
| `path` | string | Absolute path |
| `content` | string | File content |
| `mode` | string | `overwrite` (default) or `append` |

### `StrReplaceFile`

- **Path**: `kimi_cli.tools.file:StrReplaceFile`
- **Description**: Edit files using string replacement. Requires user approval. Absolute paths are required when editing files outside the working directory.

| Parameter | Type | Description |
|-----------|------|-------------|
| `path` | string | Absolute path |
| `edit` | object/array | Single edit or list of edits |
| `edit.old` | string | Original string to replace |
| `edit.new` | string | Replacement string |
| `edit.replace_all` | bool | Replace all matches, default false |

### `SearchWeb`

- **Path**: `kimi_cli.tools.web:SearchWeb`
- **Description**: Search the web. Requires search service configuration (auto-configured on Kimi Code platform).

| Parameter | Type | Description |
|-----------|------|-------------|
| `query` | string | Search keywords |
| `limit` | int | Number of results, default 5, max 20 |
| `include_content` | bool | Include page content, default false |

### `FetchURL`

- **Path**: `kimi_cli.tools.web:FetchURL`
- **Description**: Fetch webpage content, returns extracted main text. Uses fetch service if configured, otherwise uses local HTTP request.

| Parameter | Type | Description |
|-----------|------|-------------|
| `url` | string | URL to fetch |

### `Think`

- **Path**: `kimi_cli.tools.think:Think`
- **Description**: Let the agent record thinking process, suitable for complex reasoning scenarios

| Parameter | Type | Description |
|-----------|------|-------------|
| `thought` | string | Thinking content |

### `tape_info`

- **Path**: `kimi_cli.tools.tape:TapeInfo`
- **Description**: Inspect the active tape summary

No parameters.

### `tape_search`

- **Path**: `kimi_cli.tools.tape:TapeSearch`
- **Description**: Search entries in the active tape

| Parameter | Type | Description |
|-----------|------|-------------|
| `query` | string | Search text |
| `kinds` | array | Optional entry kind filters |
| `limit` | int | Maximum number of entries to return, default 10, max 20 |
| `start` | string/null | Optional inclusive start timestamp (ISO-8601) |
| `end` | string/null | Optional inclusive end timestamp (ISO-8601) |

### `tape_handoff`

- **Path**: `kimi_cli.tools.tape:TapeHandoff`
- **Description**: Append a new handoff anchor to the active tape

| Parameter | Type | Description |
|-----------|------|-------------|
| `name` | string | Anchor name, default `handoff` |
| `summary` | string/null | Optional summary stored at `state.summary` |
| `state` | object/null | Optional anchor metadata map |

### `tape_reset`

- **Path**: `kimi_cli.tools.tape:TapeReset`
- **Description**: Reset the active tape and create a fresh bootstrap anchor

| Parameter | Type | Description |
|-----------|------|-------------|
| `archive` | bool | Whether to archive the current tape before reset, default `false` |

## Tool security boundaries

**Working directory restrictions**

- File reading and writing are typically done within the working directory
- Absolute paths are required when reading files outside the working directory
- Write and edit operations require user approval; absolute paths are required when operating on files outside the working directory

**Approval mechanism**

The following operations require user approval:

| Operation | Approval required |
|-----------|-------------------|
| Shell command execution | Each execution |
| File write/edit | Each operation |
| MCP tool calls | Each call |
