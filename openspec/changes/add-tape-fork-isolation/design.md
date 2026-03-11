## Context

`add-tape-memory-system` 已经把 Kimi Code CLI 的主会话迁到 tape-native runtime，但其中有意留了两个 stopgap：

- `src/kimi_cli/tools/multiagent/task.py` 仍给每个 subagent 分配独立 tape 文件，并显式说明 fork / merge-back 语义留给后续 change。
- `src/kimi_cli/soul/slash.py` 的 `/init` 仍在临时目录里构造独立 `TapeService + FileTapeStore`，绕开当前活动 tape。

对照 Bub 当前实现，这两处都偏离了目标模型。Bub 的关键点不是“子代理有自己的一条文件”，而是：

- `ForkTapeStore` 用 `contextvars` 提供作用域内 overlay；
- `Agent.run(...)` 每次都在 `fork_tape(...)` 里运行；
- `session="inherit" | "temp" | <custom>` 决定 tape 选择与 merge-back 行为；
- tool 调用通过 `ToolContext.state` 拿到当前运行的 session/tape 身份，而不是静态根 runtime。

当前 Kimi 的最大缺口有三个：

1. `TapeService` 还没有 Bub 风格的 fork scope。
2. `Task` 工具没有 Bub 风格的 subagent 调用契约，仍依赖 Kimi 私有的参数与独立文件式 sub tape。
3. `DenwaRenji` 目前只暴露 `tape_name/tape_service/tape_context/run_id`，没有当前 `session_id` 和运行时 `state`，因此嵌套 subagent 无法正确继承“当前活动会话”，只能退回根 `runtime.session`。

## Goals / Non-Goals

**Goals:**

- 在 `kimi-cli` 层引入 Bub 风格的 `ForkTapeStore` overlay 与 `fork_tape(..., merge_back=...)`。
- 让 subagent 调度除了公共名称仍为 `Task` 之外，其余输入契约与运行时行为都对齐 Bub。
- 让嵌套 subagent 能基于“当前活动运行上下文”而不是根 runtime session 决定继承目标。
- 让 `/init` 等隔离执行路径复用同一套 tape runtime / session 策略，而不是继续手工创建独立 tape 目录。
- 保持 `kosong` 继续扮演 Republic 层原语，`kimi-cli` 继续扮演 Bub 层业务编排。

**Non-Goals:**

- 本次唯一保留的 Kimi 差异是公共工具名称仍为 `Task`；除此之外，subagent 的输入契约、session 语义与运行时流转都按 Bub 收口。
- 本次不实现官网里的多 anchor recall / graph memory；默认上下文仍是 `LAST_ANCHOR`。
- 本次不把 Web 的“按 turn 持久 fork 新 session”产品行为改造成 Bub 风格 overlay；那是另一个问题域。
- 本次不把 `FileTapeStore` 或 `ForkTapeStore` 下沉回 `packages/kosong/`。
- 本次不改动现有 fixed/dynamic subagent 的 agent spec 装载方式，只改运行时 session/tape 行为。

## Decisions

### 1. `ForkTapeStore` 放在 `kimi-cli`，作为 Bub 层 store wrapper

决策：

- 在 `src/kimi_cli/tape/store.py` 中新增 Bub 风格 `ForkTapeStore`，包装现有 `FileTapeStore` 或其他 async tape store。
- `ForkTapeStore` 使用 `contextvars` 维护当前作用域的 overlay store。
- 读取时返回 `parent entries + overlay entries`；当 overlay 内出现新的 anchor 且 query 是 `after_last` 或 `after_anchor(name)` 时，需要像 Bub 一样在该作用域里截断父可见结果。
- 退出 fork scope 时：
  - `merge_back=True`：把 overlay 中该 tape 的 entries 以原顺序 append 回父 store；
  - `merge_back=False`：丢弃 overlay。

原因：

- 这正是 Bub 的实现边界：`ForkTapeStore` 不在 Republic，而在应用层。
- 我们上一轮已经决定 `FileTapeStore` 和 `TapeService` 属于 `kimi-cli`；fork overlay 继续放在这一层最一致。

备选方案：

- 放进 `packages/kosong`：会重新打破已经确定的 Republic/Bub 分层。
- 只在 `Task` 里手工实现“读父、写子、结束后复制回去”：会把 fork 语义重新散落到业务层。

### 2. `TapeService` 成为 fork 生命周期与 session 解析的统一入口

决策：

- `TapeService` 新增 `fork_tape(tape_name, merge_back=True)`，作为所有 fork scope 的统一 async context manager。
- `TapeService` 新增/收敛 session 解析 helpers，用于把 `session_id + workspace` 解析成 `tape_name`，并为 subagent / helper runs 提供一致的 session 策略入口。
- 默认应用级 `TapeService` 将持有 `ForkTapeStore(FileTapeStore(...))`，而不是裸 `FileTapeStore(...)`。

原因：

- Bub 的 `Agent.run(...)` 是通过 `agent.tapes.fork_tape(...)` 组织运行时；把 fork scope 收敛到 `TapeService` 最符合现有 Kimi 架构。
- 如果 `Task`、`/init`、其他隔离运行路径各自决定如何 fork，就会很快重复实现 session 选择和 merge-back 规则。

备选方案：

- 在 `KimiSoul` 或 `Task` 里直接操作 store：会让 `tape_service` 重新退化成只读写、不编排生命周期的薄层。

### 3. `DenwaRenji` 需要暴露当前 `session_id` 与运行时 `state`

决策：

- 扩展 `src/kimi_cli/soul/denwarenji.py` 中的 `DMail`，至少新增：
  - `session_id`
  - `state`
- `KimiSoul._step()` 在绑定当前 DMail 时，除了 `tape_name/tape_service/tape_context/run_id`，还要绑定当前 session identity 与运行时状态快照。
- 所有 tape-native tools 与新的 subagent session 解析都优先读取 `DenwaRenji` 中的当前运行上下文。

原因：

- 当前 fixed/dynamic subagent 的 `runtime.session` 只是从根 runtime 复制来的静态对象；一旦出现嵌套 subagent，它并不等于“当前正在运行的会话”。
- Bub 的 `subagent` tool 依赖 `ToolContext.state["session_id"]` 判断 inherit/temp/custom；我们在 Kimi 里的等价物就是 `DenwaRenji + DMail`。

备选方案：

- 继续从 `runtime.session` 推断当前 session：嵌套 subagent 会错误继承到根会话，而不是直接父会话。

### 4. `Task` 保留名称，但其余调用契约与运行时行为对齐 Bub 的 `subagent` tool

决策：

- `Task` 保留现有工具名，但输入契约对齐 Bub 的 `subagent`：
  - `prompt`
  - `model`
  - `session`
  - `allowed_tools`
  - `allowed_skills`
- `session` 语义与 Bub 一致：
  - `temp`：默认值，创建 `temp/<uuid>` session，隔离运行，不 merge back；
  - `inherit`：复用当前 DMail 的 `session_id`，进入同一条 tape 的 fork scope，结束时 merge back；
  - `<custom>`：使用调用方给定的稳定 session id，对应独立 tape。
- `Task` 不再自己分配 `context_sub_N.jsonl` 之类的独立文件名；subagent tape 统一通过 `TapeService.session_tape_name(...)` / session 策略解析。
- `Task` 在运行子 agent 时会传播当前 DMail 中的运行时 `state`，并对齐 Bub 的 `allowed_tools/allowed_skills/model` 传递方式。

原因：

- 这就是 Bub `subagent` tool 的核心模型；如果只迁 session 而不迁调用契约，仍然会保留一条 Kimi 私有的 subagent 主路径。
- 保留 `Task` 工具名可以满足当前仓库命名约束，但不应再成为继续偏离 Bub 行为的理由。

备选方案：

- 继续维持 `description/subagent_name/prompt` 这类 Kimi 私有调用面：会让“命名保留”演变成“整条调用面都不对齐 Bub”。

### 5. `/init` 复用统一 session 策略，而不是手工创建独立 tape 目录

决策：

- `/init` 不再构造独立临时目录下的 `TapeService(FileTapeStore(...))`。
- `/init` 改为复用主应用的 `TapeService`，并通过统一的临时 session 策略运行一次隔离 soul。
- `/init` 默认使用 `temp/...` 风格的 session identity，因此仍然保持“与当前活动会话隔离、默认不 merge back”。

原因：

- 当前 `/init` 的手工临时 store 是典型 stopgap；如果保留它，fork/session 语义就无法真正统一。
- Bub 的做法不是“到处建不同 store”，而是“统一 store + session/tape/fork 选择策略”。

备选方案：

- 让 `/init` 直接在当前 tape 上 `fork_tape(merge_back=False)`：会继承当前活动上下文，而不是得到 Bub 风格的 fresh `temp` session。

## Risks / Trade-offs

- `[Risk] merge_back 把过多子代理轨迹写回父 tape，主上下文噪音上升`
  → `Mitigation`: 保持 `Task.session` 默认值为 `temp`，只有显式 `inherit` 才 merge back。

- `[Risk] contextvars overlay 在并发 tool/subagent 运行时泄漏到错误协程`
  → `Mitigation`: 复用 Bub 的 store 组织方式，并补覆盖并发/nested fork 的单测。

- `[Risk] `Task` 的参数面从 Kimi 私有契约收敛到 Bub 契约后，现有 agent prompt 和工具文档需要同步`
  → `Mitigation`: 把工具描述、默认 agent 文案与回归测试一起更新，明确唯一保留差异只有工具名。

- `[Risk] `runtime.session` 仍然被其他路径误当成“当前活动会话”`
  → `Mitigation`: 统一约定“运行期 current session/tape 以 `DenwaRenji` 为准”，并在新逻辑中不再从 `runtime.session` 读取 inherit 目标。

## Migration Plan

1. 在 `src/kimi_cli/tape/store.py` 和 `src/kimi_cli/tape/service.py` 实现 `ForkTapeStore` 与 `fork_tape(...)`。
2. 扩展 `DMail/DenwaRenji`，让当前 tool runtime context 能暴露 `session_id` 与运行时 `state`。
3. 改造 `Task`：
   - 把输入契约收成 Bub 风格的 `prompt/model/session/allowed_tools/allowed_skills`；
   - 删除独立 `context_sub_*.jsonl` 文件分配逻辑；
   - 改用共享 `TapeService` + session 策略运行 subagent，并传播当前运行时 `state`。
4. 改造 `/init`，让它走统一的临时 session 策略。
5. 补测试与文档：
   - fork overlay / merge_back
   - nested subagent inherit
   - `temp` 不 merge back
   - `/init` 不再依赖独立临时 store

## Open Questions

- 无。
