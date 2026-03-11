# session-memory Specification

## Purpose
TBD - created by archiving change add-tape-memory-system. Update Purpose after archive.
## Requirements
### Requirement: Session context SHALL be persisted as an append-only tape
系统 SHALL 为每个 session 维护独立的 append-only tape，并通过全局 file-backed tape store 持久化。该 store SHOULD 对齐 Bub，使用独立的 `<tape_name>.jsonl` 文件保存每条 tape，并通过 workspace 与 session 的映射确定 `tape_name`。该 tape MUST 作为会话上下文的唯一持久化来源，并能够记录至少 `message`、`tool_call`、`tool_result`、`event` 和 `anchor` 条目。

#### Scenario: New session initializes tape storage
- **WHEN** 系统为一个工作目录创建新的 session
- **THEN** 系统会为该 session 解析出稳定的 `tape_name`
- **THEN** 全局 tape store 中会创建或打开对应的 file-backed tape
- **THEN** 系统会为该 tape 写入一个 bootstrap anchor 作为初始边界

#### Scenario: Tape records independent tool entries
- **WHEN** 系统记录一次包含工具调用的交互
- **THEN** tool call 与 tool result 会以独立的 tape entry 追加写入
- **THEN** 系统不会把工具调用结果仅仅折叠成普通 `message` 来规避 tape 语义

### Requirement: Default session identity SHALL be stable across runtime restarts
系统 SHALL 将默认 session identity 视为来源驱动的稳定键，而不是“每次启动进程都新建一个 UUID session”。对于未显式指定 session 的主路径，系统 MUST 优先解析稳定的默认 session id，再通过 `workspace + session_id` 映射到同一条 tape。显式新会话 MUST 成为单独入口。

#### Scenario: Default shell startup reuses the same session
- **WHEN** 用户在同一工作目录中重复启动默认 shell/CLI 主路径，且没有显式指定新 session
- **THEN** 系统会解析出同一个稳定的默认 session id
- **THEN** 系统会复用同一条 tape，而不是因为重启进程就创建新的 UUID session

#### Scenario: Explicit new session creates a fresh tape
- **WHEN** 用户显式请求创建新会话
- **THEN** 系统会生成新的 session id
- **THEN** 系统会把该新 session id 映射到新的 tape
- **THEN** 旧 session/tape 仍然保留，不会被隐式截断

#### Scenario: Default startup must not truncate an existing tape
- **WHEN** 默认启动路径命中了一个已存在的稳定 session id
- **THEN** 系统会打开已有 tape 并继续使用它
- **THEN** 系统不会沿用旧的 destructive create 语义去清空该 tape

### Requirement: Runtime turn recording SHALL be orchestrated by a shared tape manager
系统 SHALL 通过共享的 tape manager 记录一次完整交互，而不是在应用层生命周期中散落追加各类 tape entry。该编排过程 MUST 能为同一次运行关联统一的 `run_id`，并以稳定顺序写入本轮交互产物。

#### Scenario: Record a chat turn through the tape manager
- **WHEN** 系统完成一次包含用户输入、模型输出、工具调用和 usage 的交互
- **THEN** tape manager 会把该次交互对应的 message、tool_call、tool_result、assistant output 和 run event 追加到当前 tape
- **THEN** 与同一次运行相关的条目会携带相同的 `run_id`

### Requirement: Runtime model execution SHALL accept tape/context directly
系统 SHALL 提供 tape-aware runtime 入口，使主运行时能够直接把 `tape` 与 `TapeContext` 交给 `kosong` 发起一次 step，而不是先在应用层手工构造最终的 `Message[]` 作为唯一主路径。

#### Scenario: Run a step from tape/context
- **WHEN** 主运行时发起一次新的模型调用
- **THEN** 调用方可以直接传入当前 tape 与生效中的 `TapeContext`
- **THEN** 系统会在 `kosong` 内部完成上下文选择、prompt message 构造、请求准备与 turn 记录

#### Scenario: Legacy message-based step remains available
- **WHEN** 兼容路径或底层测试仍使用 `step(history: Sequence[Message])`
- **THEN** 系统仍可支持该低阶入口
- **THEN** 但主运行时不再要求先在应用层手工拼装 `Message[]`

### Requirement: Prompt context SHALL be built through a shared tape context selector
系统 SHALL 使用共享的 `TapeContext.select` 规则把 tape entries 转换为 prompt `Message[]`。默认选择语义 MUST 对齐 Bub：从最新 anchor 之后选择条目，并把 `message`、`tool_call`、`tool_result` 转换为 prompt messages，同时跳过 `anchor` 和 `event` 条目。

#### Scenario: Resume session from the latest anchor boundary
- **WHEN** 用户继续一个已有 tape 的 session
- **THEN** 系统会从最新 anchor 之后的条目恢复工作上下文
- **THEN** 系统不会要求 anchor `state` 具备固定 schema 才能恢复上下文

#### Scenario: Build prompt messages from tape entries
- **WHEN** selector 处理一组 tape entries
- **THEN** `message` entry 会直接进入 prompt messages
- **THEN** `tool_call` entry 会被映射为 assistant `tool_calls` message
- **THEN** `tool_result` entry 会被映射为 tool role message
- **THEN** `anchor` 和 `event` entry 默认不会进入 prompt messages

### Requirement: Handoff SHALL append a caller-provided anchor state
系统 SHALL 提供 Bub/Republic-compatible 的 `handoff` 能力。handoff MUST 通过向 tape 追加新的 `anchor` 完成基线切换，而不是重写或截断历史。调用方 MAY 提供 `summary` 等状态字段，这些字段会被写入新的 anchor `state`。本 change 要求该能力同时接入现有 CLI/slash 路径和 Bub-compatible `tape.handoff` agent tool，但暂不要求实现 internal command。

#### Scenario: User invokes handoff
- **WHEN** 用户执行 `/handoff`
- **THEN** 系统会向当前 tape 追加新的 `anchor`
- **THEN** 用户提供的名称与状态会被写入该 anchor

#### Scenario: Handoff without caller-provided summary
- **WHEN** 调用方没有直接提供 summary
- **THEN** 系统仍然会创建新的 anchor
- **THEN** handoff service 不会因为缺少 summary 而自行生成新的总结文本

### Requirement: Context boundary management SHALL not preserve `/compact`
系统 SHALL 以 `handoff + anchor boundary` 作为唯一的上下文边界切换模型。本 change MUST NOT 保留旧 `/compact` 作为手动命令、兼容 shim 或自动 fallback。

#### Scenario: User shortens context
- **WHEN** 用户需要缩短当前有效上下文
- **THEN** 系统通过 `/handoff` 建立新的 anchor 边界
- **THEN** 系统不会要求用户再通过独立的 `/compact` 命令重写历史

#### Scenario: Runtime encounters long context
- **WHEN** 运行时发现上下文过长
- **THEN** 系统不会隐式触发旧的自动 compaction fallback
- **THEN** 上下文边界管理仍然保持在显式的 tape / anchor 模型内

### Requirement: Anchor state SHALL remain a generic metadata map
系统 SHALL 将 anchor `state` 视为泛型元数据字典，而不是固定的累计摘要 schema。实现 MAY 在特定 handoff 场景下写入 `summary` 等约定字段，但底层 tape 抽象 MUST NOT 强制要求这些字段存在。

#### Scenario: Bootstrap anchor uses non-summary metadata
- **WHEN** 系统创建 bootstrap anchor 或 reset 后的初始 anchor
- **THEN** anchor `state` 可以保存 `owner`、`archived` 等非 summary 元数据
- **THEN** 这些字段不会破坏后续上下文选择

### Requirement: Reset SHALL be a tape-native operation
系统 SHALL 提供 `/reset`、`tape.reset` 与对应 tape-native reset 操作来重置当前活动 tape。重置后系统 MUST 重新建立新的 bootstrap anchor，使会话可以继续运行。

#### Scenario: Reset current tape
- **WHEN** 用户执行 `/reset`
- **THEN** 系统会重置当前活动 tape
- **THEN** 旧的活动上下文不会继续作为当前 prompt 来源
- **THEN** 系统会立即创建新的 bootstrap anchor

#### Scenario: Agent invokes tape reset
- **WHEN** agent 调用 `tape.reset`
- **THEN** 系统会重置当前活动 tape
- **THEN** 系统会立即创建新的 bootstrap anchor
- **THEN** 该能力不依赖 checkpoint 或历史回滚语义

#### Scenario: Reset with archive
- **WHEN** 用户执行带归档选项的 `/reset`
- **THEN** 系统会先归档当前 tape 的既有条目
- **THEN** 再重置活动 tape 并创建新的 bootstrap anchor

### Requirement: Users SHALL be able to inspect and query the active tape
系统 SHALL 提供 tape-native 的观测与查询命令，至少包括 `/tape:info`、`/tape:anchors`、`/tape:search` 以及对应的 Bub-compatible `tape.info`、`tape.search` agent tools。file-backed tape search 的默认匹配策略 SHOULD 对齐 Bub：优先子串匹配，必要时回退到基于 `rapidfuzz` 的模糊匹配。agent tool 的默认显示契约 SHOULD 对齐 Bub；CLI slash MAY 在保持同一字段语义的前提下做更适合终端阅读的展示特化。

#### Scenario: Inspect tape state
- **WHEN** 用户执行 `/tape:info`
- **THEN** 系统返回当前 tape 名称、条目数、anchor 数、最近 anchor 名称和最近 anchor 之后的条目数
- **THEN** 默认输出可以采用 CLI 友好的列表形态
- **THEN** 但字段语义必须与 Bub 的 `tape.info` 保持同构，例如 `name`、`entries`、`anchors`、`last_anchor`、`entries_since_last_anchor`、`last_token_usage`

#### Scenario: List anchors
- **WHEN** 用户执行 `/tape:anchors`
- **THEN** 系统返回当前 tape 中可见的 anchor 列表
- **THEN** 默认输出以 anchor 名称列表为主，而不是默认展开额外的 Kimi 私有字段

#### Scenario: Search current tape
- **WHEN** 用户执行 `/tape:search` 并提供查询文本
- **THEN** 系统会基于当前活动 tape 的真实条目返回匹配结果
- **THEN** 匹配过程会优先使用子串匹配，并可按 Bub 兼容策略使用模糊匹配补足召回
- **THEN** 默认结果表示应与 Bub 的 `tape.search` 保持同构的结构化列表语义，优先返回带 `date` 与 `data` 的条目表示，而不是 CLI 私有摘要行

#### Scenario: Agent inspects tape state through tools
- **WHEN** agent 调用 `tape.info` 或 `tape.search`
- **THEN** 系统会基于该次 tool 调用所属的当前活动 tape 返回结果
- **THEN** 工具实现不会退回到静态 session 文件路径推断
- **THEN** `tape.info` 与 `tape.search` 的默认文本格式应保持 Bub-compatible 契约
- **THEN** slash 路径可以复用同一字段语义，但不要求逐字共享同一文本形态

