## Context

`add-tape-memory-system` 已经把 Kimi Code CLI 的主会话迁到 tape-native runtime，并明确了分层边界：

- `packages/kosong` 承担 Republic 层原语与 runtime seam
- `src/kimi_cli/tape/` 承担 Bub 层 file-backed store、session 解析与应用级编排

当前真正还没有完全对齐 Bub 的地方，是 subagent 模型本身。

Kimi 现状仍然保留了一套独立的子代理类型系统：

- `agentspec.subagents`
- `LaborMarket`
- `CreateSubagent`
- `Task(subagent_name=...)`

这套设计让“选哪个子代理”和“这次运行怎么隔离、跑在哪条 tape 上”耦在了一起。Bub 则没有这层额外抽象。它的 `subagent` tool 只做一件事：

- 使用当前运行中的 agent
- 在新的或继承的 session 上再运行一次
- 运行差异完全由 invocation-time 参数决定

这也是 Bub 当前这组能力真正统一的原因：

- `ForkTapeStore` 负责 overlay
- `TapeService` 负责 session -> tape
- `ToolContext.state` 负责把当前 session/runtime state 暴露给工具
- `subagent` 只是当前 agent 的一次递归运行

本次 change 的目标，是把 Kimi 里最后这一层也收敛到 Bub：

- 保留公共工具名 `Task`
- 但删除 Kimi 的固定/动态子代理类型系统
- 让 `Task` 变成 Bub 风格的当前 agent 递归运行入口

## Goals / Non-Goals

**Goals:**

- 在 `kimi-cli` 层继续采用 Bub 风格的 `ForkTapeStore` overlay 与 `fork_tape(..., merge_back=...)`
- 让 `Task` 在语义上完全等价于 Bub 的 `subagent`，只保留公共工具名差异
- 让 `Task` 的运行时行为只由 `prompt`、`session`、`model`、`allowed_tools`、`allowed_skills` 决定
- 删除 Kimi 私有的 subagent 类型系统及其运行时依赖
- 让 `/init` 等 helper run 复用统一的 session/tape/fork 策略

**Non-Goals:**

- 本次不引入官网里的多 anchor recall / graph memory；默认上下文仍是 `LAST_ANCHOR`
- 本次不改动 `packages/kosong` 已确定的 Republic 层边界
- 本次不把 Bub 的 hook framework、channel framework 或 skill registry 整体迁进来
- 本次不改变公共工具名 `Task`；命名差异允许保留

## Decisions

### 1. `ForkTapeStore` 继续放在 `kimi-cli`，作为 Bub 层 store wrapper

决策：

- 在 `src/kimi_cli/tape/store.py` 中实现/保留 Bub 风格 `ForkTapeStore`
- `ForkTapeStore` 使用 `contextvars` 维护当前作用域的 overlay store
- 读取时返回 `parent entries + overlay entries`
- 当 overlay 内出现新的 anchor 且 query 使用 `LAST_ANCHOR` 或 `after_anchor(name)` 时，以 overlay 内最新匹配 anchor 重新定义可见边界
- 退出 fork scope 时：
  - `merge_back=True`：把 overlay entries 以原顺序 append 回父 tape
  - `merge_back=False`：直接丢弃 overlay

原因：

- 这是 Bub 当前的实际实现边界
- fork 语义属于应用级 store 组织，而不是 Republic 原语

### 2. `TapeService` 是唯一的 session/tape/fork 生命周期入口

决策：

- `TapeService` 负责：
  - `session_id + workspace -> tape_name`
  - `resolve_session_id(...)`
  - `build_temp_session_id(...)`
  - `fork_tape(tape_name, merge_back=...)`
- 默认应用级 `TapeService` 持有 `ForkTapeStore(FileTapeStore(...))`
- 所有 subagent 与 helper run 都必须通过 `TapeService` 进入 fork/session 作用域

原因：

- 这让 session 选择与 merge-back 规则不会散落到 `Task`、`/init`、`KimiSoul` 各处
- 这也和 Bub 的 `agent.tapes.*` 编排方式保持一致

### 3. `DenwaRenji` 作为 Bub `ToolContext.state` 的 Kimi 等价物

决策：

- `src/kimi_cli/soul/denwarenji.py` 中的 `DMail` 必须暴露：
  - `tape_name`
  - `tape_service`
  - `tape_context`
  - `run_id`
  - `session_id`
  - `state`
- `KimiSoul._step()` 必须在每次运行时绑定这组当前活动上下文
- 所有 tape-native tools 与 `Task` 都从 `DenwaRenji` 读取当前 session/runtime state，而不是从静态 `runtime.session` 推断

原因：

- Bub 的 `subagent` 能正确实现 `inherit/temp/custom`，前提就是工具能拿到“当前这次运行”的 session id
- 在 Kimi 里，这个当前活动上下文只能来自 `DenwaRenji`

### 4. `Task` 只保留名字，运行时语义完全对齐 Bub

决策：

- 保留公共工具名 `Task`
- 删除 Kimi 私有参数：
  - `subagent_name`
  - `description`
- `Task` 只保留 Bub 风格参数：
  - `prompt`
  - `session`
  - `model`
  - `allowed_tools`
  - `allowed_skills`
- `Task` 调用时不再从 `LaborMarket` 选择另一个 agent，而是从当前 `DenwaRenji.state` 中拿到“当前运行 agent”，并在新的或继承的 session 上再次运行它
- `session` 语义与 Bub 对齐：
  - `temp`：默认值，生成 `temp/<uuid>` session，不 merge back
  - `inherit`：复用当前活动 session，进入同一条 tape 的 fork scope，并在退出时 merge back
  - `<custom>`：使用显式 session id，对应稳定独立 tape

原因：

- 这正是 Bub 当前 `subagent` tool 的行为模型
- 这能把“agent 身份”和“这次运行怎么隔离”重新解耦

### 5. 删除 Kimi 私有的 subagent 类型系统

决策：

- 删除或停用：
  - `agentspec.subagents`
  - `LaborMarket`
  - `copy_for_fixed_subagent(...)`
  - `copy_for_dynamic_subagent(...)`
  - `CreateSubagent`
  - 默认 agent 中的 `coder` 子代理配置及相关文件
- 文档中不再把“固定/动态子代理类型”作为推荐用法

原因：

- 这些组件只服务于 Kimi 私有的 subagent type hierarchy
- 一旦 `Task` 采用 Bub 风格递归运行，它们就会成为重复且冲突的抽象层

### 6. `/init` 继续隔离，但改成统一的 `temp` session helper run

决策：

- `/init` 不再手工创建独立 `TapeService(FileTapeStore(...))`
- `/init` 改为复用主应用的共享 `TapeService`
- `/init` 运行在 `temp/...` session 上，并通过 `fork_tape(..., merge_back=False)` 保持与当前活动会话隔离

原因：

- `/init` 本质上是高噪音的辅助运行
- 它应该继续隔离，但隔离机制必须与主系统完全一致

## Risks / Trade-offs

- `[Risk] 删除 Kimi 的 subagent type system 会破坏现有 agent spec 与文档`
  → `Mitigation`: 本次 change 明确包含 agentspec、默认 agent、文档与测试快照的同步删除/重写

- `[Risk] `Task` 失去 `description/subagent_name` 后，现有 UI/wire 事件可能缺少标签`
  → `Mitigation`: 先以 `prompt` 摘要或工具名作为事件展示文本，不保留 Kimi 私有参数作为运行时契约

- `[Risk] 嵌套 `inherit` 若仍从根 runtime 推断 session，会再次产生错误继承`
  → `Mitigation`: 强制所有当前 session/tape 解析以 `DenwaRenji` 为准，并为 nested inherit 补回归测试

- `[Risk] 迁移后用户失去“固定 coder 子代理”这类配置入口`
  → `Mitigation`: 明确新的推荐方式是用 `Task` 的 invocation-time 参数控制一次子运行，而不是长期维护子代理类型

## Migration Plan

1. 保留并收敛 `ForkTapeStore` / `TapeService`，确保 fork/session helpers 完整对齐 Bub
2. 扩展 `DMail/DenwaRenji`，使其完整承载当前 agent、session 与运行时 state
3. 重写 `Task`：
   - 删除 `subagent_name/description`
   - 删除对 `LaborMarket` 与 `CreateSubagent` 的依赖
   - 改成“当前 agent 在新的或继承的 session 上再次运行”
4. 删除默认 agent 中的 `subagents` 配置与相关 agent spec 文件
5. 删除或停用 Kimi 私有的 subagent type runtime 与文档
6. 改造 `/init` 以复用统一 `temp` session helper run
7. 补齐测试、文档与快照

## Open Questions

- 无。
