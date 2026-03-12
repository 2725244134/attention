# Agent 与 Task 运行

Agent 定义了 AI 的行为方式，包括系统提示词和可用工具。你可以使用内置 Agent，也可以创建自定义 Agent。当前版本不再支持在 Agent 文件中声明固定/动态子 Agent 类型；`Task` 工具会直接把“当前 Agent”在另一条会话上再次运行。

## 内置 Agent

Kimi Code CLI 提供两个内置 Agent。启动时可以通过 `--agent` 参数选择：

```sh
kimi --agent okabe
```

### `default`

默认 Agent，适合通常情况使用。启用的工具：

`Task`、`SetTodoList`、`Shell`、`ReadFile`、`ReadMediaFile`、`Glob`、`Grep`、`WriteFile`、`StrReplaceFile`、`SearchWeb`、`FetchURL`、`tape_info`、`tape_search`、`tape_handoff`、`tape_reset`

注意：以上是 agent tool 名称。CLI slash 命令仍然保持 `/tape:info`、`/tape:anchors`、`/tape:search` 等命名，不受这次改动影响。

### `okabe`

实验性 Agent，用于实验新的提示词和工具。目前沿用 `default` 的工具集。

## 自定义 Agent 文件

Agent 使用 YAML 格式定义。通过 `--agent-file` 参数加载自定义 Agent：

```sh
kimi --agent-file /path/to/my-agent.yaml
```

**基本结构**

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

**继承与覆盖**

使用 `extend` 可以继承其他 Agent 的配置，只覆盖需要修改的部分：

```yaml
version: 1
agent:
  extend: default  # 继承默认 Agent
  system_prompt_path: ./my-prompt.md  # 覆盖系统提示词
  exclude_tools:  # 排除某些工具
    - "kimi_cli.tools.web:SearchWeb"
    - "kimi_cli.tools.web:FetchURL"
```

`extend: default` 会继承内置的默认 Agent。你也可以指定相对路径继承其他 Agent 文件。

**配置字段**

| 字段 | 说明 | 是否必填 |
|------|------|----------|
| `extend` | 继承的 Agent，可以是 `default` 或相对路径 | 否 |
| `name` | Agent 名称 | 是（继承时可省略） |
| `system_prompt_path` | 系统提示词文件路径，相对于 Agent 文件 | 是（继承时可省略） |
| `system_prompt_args` | 传递给系统提示词的自定义参数，继承时会合并 | 否 |
| `tools` | 工具列表，格式为 `模块:类名` | 是（继承时可省略） |
| `exclude_tools` | 要排除的工具 | 否 |
## 系统提示词内置参数

系统提示词文件是一个 Markdown 模板，可以使用 `${VAR}` 语法引用变量。内置变量包括：

| 变量 | 说明 |
|------|------|
| `${KIMI_NOW}` | 当前时间（ISO 格式） |
| `${KIMI_WORK_DIR}` | 工作目录路径 |
| `${KIMI_WORK_DIR_LS}` | 工作目录文件列表 |
| `${KIMI_AGENTS_MD}` | AGENTS.md 文件内容（如果存在） |
| `${KIMI_SKILLS}` | 加载的 Skills 列表 |

你也可以通过 `system_prompt_args` 定义自定义参数：

```yaml
agent:
  system_prompt_args:
    MY_VAR: "自定义值"
```

然后在提示词中使用 `${MY_VAR}`。

**系统提示词示例**

```markdown
# My Agent

You are a helpful assistant. Current time: ${KIMI_NOW}.

Working directory: ${KIMI_WORK_DIR}

${MY_VAR}
```

## `Task` 的运行方式

`Task` 保留了 Kimi 的公共工具名，但运行时语义已经对齐 Bub 的 `subagent`：

- 它不会从 Agent 文件中选择另一个固定/动态子 Agent 类型
- 它会读取当前运行中的 Agent，并在新的或继承的会话上再次运行这个 Agent
- 运行差异完全由本次调用参数决定

`Task` 的会话语义如下：

- `session="temp"`（默认）：在隔离的临时会话 / tape 中运行，结束后不 merge back。
- `session="inherit"`：复用当前活动会话，在同一条 tape 的 fork scope 中运行，结束后 merge back。
- `session="<custom>"`：使用指定的稳定会话 ID，对应独立持久的 tape。

`Task` 还支持以下运行时约束：

- `model`：仅作用于本次子运行的模型覆写
- `allowed_tools`：仅作用于本次子运行的工具白名单
- `allowed_skills`：仅作用于本次子运行的 Skill 白名单

这种模型的好处是：

- 不需要维护额外的子 Agent 类型层级
- 子运行的隔离方式与主会话共享同一套 tape / fork / session 机制
- 更容易通过参数控制单次运行，而不是维护长期配置分支

## 内置工具列表

以下是 Kimi Code CLI 内置的所有工具。

### `Task`

- **路径**：`kimi_cli.tools.multiagent:Task`
- **描述**：发起一次子运行来执行特定任务。工具会保留 Kimi 的公共名称 `Task`，但运行时行为对齐 Bub 的 `subagent`：它会把当前 Agent 在新的或继承的会话上再次运行，而不是选择另一个预定义子 Agent 类型。

| 参数 | 类型 | 说明 |
|------|------|------|
| `prompt` | string | 任务详细描述 |
| `session` | string | 会话策略：`temp`、`inherit` 或自定义会话 ID |
| `model` | string | 可选的模型名覆写，仅作用于本次子运行 |
| `allowed_tools` | array | 可选工具白名单，仅作用于本次子运行 |
| `allowed_skills` | array | 可选 Skill 白名单，仅作用于本次子运行 |

### `SetTodoList`

- **路径**：`kimi_cli.tools.todo:SetTodoList`
- **描述**：管理待办事项列表，跟踪任务进度

| 参数 | 类型 | 说明 |
|------|------|------|
| `todos` | array | 待办事项列表 |
| `todos[].title` | string | 待办事项标题 |
| `todos[].status` | string | 状态：`pending`、`in_progress`、`done` |

### `Shell`

- **路径**：`kimi_cli.tools.shell:Shell`
- **描述**：执行 Shell 命令。需要用户审批。根据操作系统使用对应的 Shell（Unix 使用 bash/zsh，Windows 使用 PowerShell）。

| 参数 | 类型 | 说明 |
|------|------|------|
| `command` | string | 要执行的命令 |
| `timeout` | int | 超时时间（秒），默认 60，最大 300 |

### `ReadFile`

- **路径**：`kimi_cli.tools.file:ReadFile`
- **描述**：读取文本文件内容。单次最多读取 1000 行，每行最多 2000 字符。工作目录外的文件需使用绝对路径。

| 参数 | 类型 | 说明 |
|------|------|------|
| `path` | string | 文件路径 |
| `line_offset` | int | 起始行号，默认 1 |
| `n_lines` | int | 读取行数，默认/最大 1000 |

### `ReadMediaFile`

- **路径**：`kimi_cli.tools.file:ReadMediaFile`
- **描述**：读取图片或视频文件。文件最大 100MB。仅当模型支持图片/视频输入时可用。工作目录外的文件需使用绝对路径。

| 参数 | 类型 | 说明 |
|------|------|------|
| `path` | string | 文件路径 |

### `Glob`

- **路径**：`kimi_cli.tools.file:Glob`
- **描述**：按模式匹配文件和目录。最多返回 1000 个匹配项，不允许以 `**` 开头的模式。

| 参数 | 类型 | 说明 |
|------|------|------|
| `pattern` | string | Glob 模式（如 `*.py`、`src/**/*.ts`） |
| `directory` | string | 搜索目录，默认工作目录 |
| `include_dirs` | bool | 是否包含目录，默认 true |

### `Grep`

- **路径**：`kimi_cli.tools.file:Grep`
- **描述**：使用正则表达式搜索文件内容，基于 ripgrep 实现

| 参数 | 类型 | 说明 |
|------|------|------|
| `pattern` | string | 正则表达式模式 |
| `path` | string | 搜索路径，默认当前目录 |
| `glob` | string | 文件过滤（如 `*.js`） |
| `type` | string | 文件类型（如 `py`、`js`、`go`） |
| `output_mode` | string | 输出模式：`files_with_matches`（默认）、`content`、`count_matches` |
| `-B` | int | 显示匹配行前 N 行 |
| `-A` | int | 显示匹配行后 N 行 |
| `-C` | int | 显示匹配行前后 N 行 |
| `-n` | bool | 显示行号 |
| `-i` | bool | 忽略大小写 |
| `multiline` | bool | 启用多行匹配 |
| `head_limit` | int | 限制输出行数 |

### `WriteFile`

- **路径**：`kimi_cli.tools.file:WriteFile`
- **描述**：写入文件。写入操作需要用户审批。写入工作目录外文件时，必须使用绝对路径。

| 参数 | 类型 | 说明 |
|------|------|------|
| `path` | string | 绝对路径 |
| `content` | string | 文件内容 |
| `mode` | string | `overwrite`（默认）或 `append` |

### `StrReplaceFile`

- **路径**：`kimi_cli.tools.file:StrReplaceFile`
- **描述**：使用字符串替换编辑文件。编辑操作需要用户审批。编辑工作目录外文件时，必须使用绝对路径。

| 参数 | 类型 | 说明 |
|------|------|------|
| `path` | string | 绝对路径 |
| `edit` | object/array | 单个编辑或编辑列表 |
| `edit.old` | string | 要替换的原字符串 |
| `edit.new` | string | 替换后的字符串 |
| `edit.replace_all` | bool | 是否替换所有匹配项，默认 false |

### `SearchWeb`

- **路径**：`kimi_cli.tools.web:SearchWeb`
- **描述**：搜索网页。需要配置搜索服务（Kimi Code 平台自动配置）。

| 参数 | 类型 | 说明 |
|------|------|------|
| `query` | string | 搜索关键词 |
| `limit` | int | 结果数量，默认 5，最大 20 |
| `include_content` | bool | 是否包含页面内容，默认 false |

### `FetchURL`

- **路径**：`kimi_cli.tools.web:FetchURL`
- **描述**：抓取网页内容，返回提取的主要文本内容。如果配置了抓取服务会优先使用，否则使用本地 HTTP 请求。

| 参数 | 类型 | 说明 |
|------|------|------|
| `url` | string | 要抓取的 URL |

### `Think`

- **路径**：`kimi_cli.tools.think:Think`
- **描述**：让 Agent 记录思考过程，适用于复杂推理场景

| 参数 | 类型 | 说明 |
|------|------|------|
| `thought` | string | 思考内容 |

### `tape_info`

- **路径**：`kimi_cli.tools.tape:TapeInfo`
- **描述**：查看当前活动 `tape` 的摘要信息

无参数。

### `tape_search`

- **路径**：`kimi_cli.tools.tape:TapeSearch`
- **描述**：查询当前活动 `tape` 中的条目

| 参数 | 类型 | 说明 |
|------|------|------|
| `query` | string | 查询文本 |
| `kinds` | array | 可选的条目类型过滤 |
| `limit` | int | 返回结果上限，默认 10，最大 20 |
| `start` | string/null | 可选的起始时间（ISO-8601） |
| `end` | string/null | 可选的结束时间（ISO-8601） |

### `tape_handoff`

- **路径**：`kimi_cli.tools.tape:TapeHandoff`
- **描述**：为当前活动 `tape` 追加新的 handoff anchor

| 参数 | 类型 | 说明 |
|------|------|------|
| `name` | string | anchor 名称，默认 `handoff` |
| `summary` | string/null | 可选摘要，会写入 `state.summary` |
| `state` | object/null | 可选的 anchor 元数据字典 |

### `tape_reset`

- **路径**：`kimi_cli.tools.tape:TapeReset`
- **描述**：重置当前活动 `tape`，并立即建立新的 bootstrap anchor

| 参数 | 类型 | 说明 |
|------|------|------|
| `archive` | bool | 是否在重置前归档当前 `tape`，默认 `false` |

## 工具安全边界

**工作目录限制**

- 文件读写通常在工作目录内进行
- 读取工作目录外文件需使用绝对路径
- 写入和编辑操作都需要用户审批；操作工作目录外文件时，必须使用绝对路径

**审批机制**

以下操作需要用户审批：

| 操作 | 审批要求 |
|------|---------|
| Shell 命令执行 | 每次执行 |
| 文件写入/编辑 | 每次操作 |
| MCP 工具调用 | 每次调用 |
