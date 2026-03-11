## Why

当前 Kimi Code CLI 的 tape 主链已经迁到 Bub/Republic 风格的 append-only memory，但 fork / merge-back / subagent 调用契约仍停留在过渡态。`Task` 工具现在给每个 subagent 分配独立 tape 文件，并依赖 Kimi 自己的调用面；`/init` 也仍走 disposable tape。这些路径都没有对齐 Bub 的 `ForkTapeStore + fork_tape(...) + subagent(session/model/allowed_tools/allowed_skills)` 模型。

这导致三个问题同时存在：主 agent 与 subagent 无法共享一致的 tape 边界模型，临时/并发执行缺少统一的作用域隔离，fork 出来的会话也仍然是文件复制而不是 tape-native overlay。现在需要把这部分补齐，才能让 tape 成为真正统一的 runtime seam。

## What Changes

- 在 tape runtime 中引入 Bub 风格的 fork / merge-back 机制，使一次运行或一个子代理作用域可以在临时 overlay 中读写 tape，并在退出时决定是否合并回父 tape。
- 为 subagent 引入 Bub 风格的调用契约，覆盖 `prompt`、`model`、`session`、`allowed_tools`、`allowed_skills`，并把这些参数映射到稳定的 tape 选择与 merge-back 语义。
- 将 `Task` 工具从“独立 tape 文件 stopgap + Kimi 私有调用面”改为 Bub-compatible 的 tape-native subagent 调度；唯一保留的 Kimi 差异是公共名称仍叫 `Task`。
- 将 `/init` 和其他当前依赖 disposable tape 的路径改成基于统一 session 策略与 fork scope 的隔离执行，而不是绕开活动 tape 另起文件。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `session-memory`: 增加 fork / merge-back tape overlay、subagent session 策略、以及 tape-native session fork 的 requirement。

## Impact

- `packages/kosong/src/kosong/contrib/context/tape/`: store/query/manager 需要支持 fork overlay 与 merge-back。
- `src/kimi_cli/tape/`: `TapeService` 需要暴露 Bub 风格的 `fork_tape(...)`、session -> tape 选择和 fork 生命周期。
- `src/kimi_cli/tools/multiagent/task.py`: 需要把调用参数与运行时行为收成 Bub 风格，并移除独立文件式 subagent tape 分配。
- `src/kimi_cli/soul/`: `KimiSoul`、runtime tool context、`/init` 等路径需要接入 fork scope 和 Bub-compatible subagent state 传播。
