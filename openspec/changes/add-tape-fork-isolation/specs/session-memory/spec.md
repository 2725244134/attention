## ADDED Requirements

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

### Requirement: Subagent invocation SHALL match Bub semantics except for the public tool name
系统 SHALL 让 subagent 的输入契约与运行时语义对齐 Bub；唯一允许保留的项目差异是公共工具名称仍为 `Task`。除名称外，系统 MUST 支持 Bub-compatible 的 `prompt`、`model`、`session`、`allowed_tools`、`allowed_skills` 语义，并把这些参数映射到稳定的 session id、tape 选择与 merge-back 行为。运行时 MUST 依据当前活动工具上下文解析“当前 session”，而不是退回静态根 runtime session。

#### Scenario: Task keeps its public name while using Bub-compatible input semantics
- **WHEN** agent 调用 `Task`
- **THEN** 该工具的运行时语义与 Bub 的 `subagent` tool 保持一致
- **THEN** 唯一保留的项目差异是公共工具名称仍为 `Task`

#### Scenario: Inherit session reuses the current active tape
- **WHEN** agent 调用 `Task` 并指定 `session="inherit"`
- **THEN** 子代理会复用当前活动运行上下文对应的 session id 与 tape
- **THEN** 子代理的运行会进入同一条 tape 的 fork scope
- **THEN** 当该子代理运行结束时，系统会把该 fork scope 中的新增 entries merge back 到父 tape

#### Scenario: Temp session creates an isolated disposable tape
- **WHEN** agent 调用 `Task` 并指定 `session="temp"`，或未显式指定 session 策略
- **THEN** 系统会为该子代理生成 `temp/` 前缀的 session id
- **THEN** 该 session id 会映射到独立的临时 tape
- **THEN** 子代理结束后，系统不会把该临时 tape 的 entries merge back 到父 tape

#### Scenario: Custom session persists to a dedicated tape
- **WHEN** agent 调用 `Task` 并提供显式的自定义 session id
- **THEN** 系统会用该 session id 解析出稳定的目标 tape
- **THEN** 子代理的后续运行会持续复用该自定义 session 对应的 tape，而不是新建独立文件式 subagent context

#### Scenario: Task forwards Bub-compatible runtime options
- **WHEN** agent 调用 `Task` 并传入 `model`、`allowed_tools` 或 `allowed_skills`
- **THEN** 系统会把这些运行时选项按 Bub 语义传递给子代理执行
- **THEN** 子代理不会退回到 Kimi 私有的固定参数集合

#### Scenario: Nested subagent inherits from the immediate active session
- **WHEN** 一个已经运行在临时或继承 session 中的子代理继续调用新的 `Task`，且指定 `session="inherit"`
- **THEN** 系统会继承该子代理当前活动的 session id
- **THEN** 系统不会错误回退到根 agent 的静态 session id

### Requirement: Isolated helper runs SHALL reuse the shared tape runtime
系统 SHALL 让 `/init` 等隔离 helper run 复用共享的 tape runtime 与 session 策略，而不是继续手工构造独立 `FileTapeStore` 目录。此类 helper run MUST 仍保持与当前活动会话隔离，且默认不 merge back。

#### Scenario: Init runs in an isolated temporary session
- **WHEN** 用户执行 `/init`
- **THEN** 系统会通过共享 `TapeService` 创建一个临时 session/tape 来运行该 helper
- **THEN** 该 helper run 不会直接复用当前活动 tape 作为持久上下文
- **THEN** helper run 结束后，其新增 entries 不会被 merge back 到当前活动 tape
