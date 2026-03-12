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
系统 SHALL 提供 Bub/Republic-compatible 的 `handoff` 能力。handoff MUST 通过向 tape 追加新的 `anchor` 完成基线切换，而不是重写或截断历史。调用方 MAY 提供 `summary` 等状态字段，这些字段会被写入新的 anchor `state`。CLI/slash 路径继续使用 `/handoff`；对应的 agent tool MUST 使用 provider-safe 的 `tape_handoff` 名称，而不是 dotted function name。系统暂不要求实现 internal command。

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
系统 SHALL 提供 `/reset`、`tape_reset` 与对应 tape-native reset 操作来重置当前活动 tape。重置后系统 MUST 重新建立新的 bootstrap anchor，使会话可以继续运行。

#### Scenario: Reset current tape
- **WHEN** 用户执行 `/reset`
- **THEN** 系统会重置当前活动 tape
- **THEN** 旧的活动上下文不会继续作为当前 prompt 来源
- **THEN** 系统会立即创建新的 bootstrap anchor

#### Scenario: Agent invokes tape reset
- **WHEN** agent 调用 `tape_reset`
- **THEN** 系统会重置当前活动 tape
- **THEN** 系统会立即创建新的 bootstrap anchor
- **THEN** 该能力不依赖 checkpoint 或历史回滚语义

#### Scenario: Reset with archive
- **WHEN** 用户执行带归档选项的 `/reset`
- **THEN** 系统会先归档当前 tape 的既有条目
- **THEN** 再重置活动 tape 并创建新的 bootstrap anchor

### Requirement: Users SHALL be able to inspect and query the active tape
系统 SHALL 提供 tape-native 的观测与查询命令，至少包括 `/tape:info`、`/tape:anchors`、`/tape:search` 以及对应的 provider-safe agent tools：`tape_info`、`tape_search`、`tape_handoff`、`tape_reset`。file-backed tape search 的默认匹配策略 SHOULD 对齐 Bub：优先子串匹配，必要时回退到基于 `rapidfuzz` 的模糊匹配。agent tool 的默认显示契约 SHOULD 对齐 Bub；CLI slash MAY 在保持同一字段语义的前提下做更适合终端阅读的展示特化。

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
- **WHEN** agent 调用 `tape_info` 或 `tape_search`
- **THEN** 系统会基于该次 tool 调用所属的当前活动 tape 返回结果
- **THEN** 工具实现不会退回到静态 session 文件路径推断
- **THEN** `tape_info` 与 `tape_search` 的默认文本格式应保持 Bub-compatible 契约
- **THEN** slash 路径可以复用同一字段语义，但不要求逐字共享同一文本形态

### Requirement: Runtime tape execution SHALL support scoped fork overlays
系统 SHALL 支持 Bub-compatible 的 scoped tape fork overlay。进入 fork scope 后，系统 MUST 在父 tape 之上建立当前作用域私有的 overlay；读取时必须同时考虑父 tape 与 overlay，退出时则按 `merge_back` 决定是否把 overlay entries 追加回父 tape。

#### Scenario: Merge-back fork appends overlay entries to the parent tape
- **WHEN** 运行时在某条活动 tape 上进入 `fork_tape(..., merge_back=true)` 并在该作用域内追加 entries
- **THEN** 这些新 entries 在 fork 作用域内对后续读取立即可见
- **THEN** 当 fork 作用域退出时，系统会把这些 overlay entries 按追加顺序写回父 tape

#### Scenario: Non-merge-back fork discards overlay entries
- **WHEN** 运行时在某条活动 tape 上进入 `fork_tape(..., merge_back=false)` 并在该作用域内追加 entries
- **THEN** 这些新 entries 只在该 fork 作用域内可见
- **THEN** 当 fork 作用域退出时，系统不会把这些 entries 合并回父 tape

#### Scenario: Fork-local anchor redefines the visible latest-anchor boundary
- **WHEN** fork 作用域内部追加了新的 anchor，且随后以 `LAST_ANCHOR` 或 `after_anchor(name)` 读取当前 tape
- **THEN** 系统会以该 fork 作用域内最新的匹配 anchor 作为上下文边界
- **THEN** 在该读取结果中，父 tape 中位于该边界之前的 entries 不再继续作为当前作用域的 prompt 来源

### Requirement: Task SHALL behave as Bub-style subagent invocation
系统 SHALL 保留公共工具名 `Task`，但其运行时语义 MUST 对齐 Bub 的 `subagent`。`Task` MUST 重新运行当前活动 agent，而不是从 agent spec 或 labor market 中选择另一个子代理类型。系统 MUST 仅通过 invocation-time 参数 `prompt`、`session`、`model`、`allowed_tools`、`allowed_skills` 决定该次子运行的行为。

#### Scenario: Task exposes only Bub-style runtime parameters
- **WHEN** agent 调用 `Task`
- **THEN** 该工具会暴露 `prompt`、`session`、`model`、`allowed_tools`、`allowed_skills`
- **THEN** 该工具不会再要求或依赖 `subagent_name`

#### Scenario: Task reruns the current active agent
- **WHEN** agent 调用 `Task`
- **THEN** 系统会获取当前活动运行上下文中的 agent，并在新的或继承的 session 上再次运行它
- **THEN** 系统不会从 fixed/dynamic subagent registry 中解析另一个 agent 类型

#### Scenario: Inherit session reuses the current active tape
- **WHEN** agent 调用 `Task` 并指定 `session="inherit"`
- **THEN** 子运行会复用当前活动运行上下文对应的 session id 与 tape
- **THEN** 子运行会进入同一条 tape 的 fork scope
- **THEN** 当该子运行结束时，系统会把该 fork scope 中的新增 entries merge back 到父 tape

#### Scenario: Temp session creates an isolated disposable tape
- **WHEN** agent 调用 `Task` 并指定 `session="temp"`，或未显式指定 session 策略
- **THEN** 系统会为该子运行生成 `temp/` 前缀的 session id
- **THEN** 该 session id 会映射到独立的临时 tape
- **THEN** 子运行结束后，系统不会把该临时 tape 的 entries merge back 到父 tape

#### Scenario: Custom session persists to a dedicated tape
- **WHEN** agent 调用 `Task` 并提供显式的自定义 session id
- **THEN** 系统会用该 session id 解析出稳定的目标 tape
- **THEN** 子运行的后续执行会持续复用该自定义 session 对应的 tape

#### Scenario: Task forwards model and allowlists as runtime controls
- **WHEN** agent 调用 `Task` 并传入 `model`、`allowed_tools` 或 `allowed_skills`
- **THEN** 系统会把这些运行时选项按 Bub 语义传递给当前 agent 的子运行
- **THEN** 这些选项不会回写为新的 agent type 或新的 agent spec

#### Scenario: Nested subagent inherits from the immediate active session
- **WHEN** 一个已经运行在临时或继承 session 中的子运行继续调用新的 `Task`，且指定 `session="inherit"`
- **THEN** 系统会继承该子运行当前活动的 session id
- **THEN** 系统不会错误回退到根 agent 的静态 session id

### Requirement: Kimi-specific subagent type system SHALL be removed from the runtime path
系统 MUST 删除 Kimi 私有的 subagent type runtime path，包括 `agentspec.subagents`、`LaborMarket`、`CreateSubagent` 以及默认 agent 中的固定子代理配置。运行时 MUST 不再依赖这些组件来完成子运行。

#### Scenario: Task no longer depends on fixed or dynamic subagent registries
- **WHEN** 系统执行 `Task`
- **THEN** 它不会再从固定子代理配置或动态子代理注册表中选择执行目标
- **THEN** 它会直接重用当前活动 agent 作为执行目标

#### Scenario: Default agent no longer advertises dedicated subagent types
- **WHEN** 系统加载默认 agent 配置
- **THEN** 配置中不会再定义专门的子代理类型条目来驱动 `Task`

### Requirement: Isolated helper runs SHALL reuse the shared tape runtime
系统 SHALL 让 `/init` 等隔离 helper run 复用共享的 tape runtime 与 session 策略，而不是继续手工构造独立 `FileTapeStore` 目录。此类 helper run MUST 仍保持与当前活动会话隔离，且默认不 merge back。

#### Scenario: Init runs in an isolated temporary session
- **WHEN** 用户执行 `/init`
- **THEN** 系统会通过共享 `TapeService` 创建一个临时 session/tape 来运行该 helper
- **THEN** 该 helper run 不会直接复用当前活动 tape 作为持久上下文
- **THEN** helper run 结束后，其新增 entries 不会被 merge back 到当前活动 tape

