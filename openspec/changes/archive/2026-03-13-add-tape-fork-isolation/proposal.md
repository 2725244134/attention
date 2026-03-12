## Why

当前 Kimi Code CLI 的主会话已经迁到 tape-native runtime，但 subagent 仍保留了 Kimi 私有的“固定/动态子代理类型”模型：`Task` 通过 `subagent_name` 从 `agentspec` / `LaborMarket` 中选择另一个 agent，再为它分配 session 与 tape。这个模型和 Bub 当前实现并不一致。

对照 Bub，subagent 的核心语义其实更简单：

- 公开工具只有一个 `subagent`
- 每次调用都重新运行**当前 agent**
- 行为完全由运行时参数控制：`prompt`、`session`、`model`、`allowed_tools`、`allowed_skills`
- `session="inherit" | "temp" | <custom>` 决定 tape 选择与 merge-back

如果继续保留 Kimi 的子代理类型系统，就会同时存在两套并行心智：

- 一套是 Bub 风格的 tape/session/fork runtime
- 一套是 Kimi 风格的 agent-spec-driven subagent hierarchy

这会让 `Task` 的产品语义、实现边界和文档都持续分裂。现在需要把这部分彻底收敛到 Bub：保留公共工具名 `Task`，但其余运行时语义全部按 Bub 实现。

## What Changes

- 在 tape runtime 中继续采用 Bub 风格的 `ForkTapeStore + fork_tape(...) + merge_back` 机制，作为 subagent 与 helper runs 的统一隔离模型。
- 将 `Task` 从“Kimi 子代理选择器”改成“当前 agent 的 Bub 风格递归运行入口”：
  - 保留工具名 `Task`
  - 删除 `subagent_name`
  - 删除对 fixed/dynamic subagent 类型系统的依赖
  - 仅保留 Bub 风格运行时参数：`prompt`、`session`、`model`、`allowed_tools`、`allowed_skills`
- 删除 Kimi 私有的 subagent 类型系统及其相关配置与文档，包括 `agentspec.subagents`、`LaborMarket`、`CreateSubagent` 和默认 `coder` 子代理配置。
- 将 `/init` 和其他隔离 helper run 统一收敛到共享 `TapeService` + 临时 session/fork scope，而不是继续手工构造独立 tape store。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `session-memory`: 增加 Bub-compatible 的 fork overlay、strict subagent session 语义、以及 helper run 的统一隔离策略。

## Impact

- `src/kimi_cli/tape/`: `TapeService` 与 `ForkTapeStore` 继续作为 Bub 层 runtime store 与 fork 生命周期入口。
- `src/kimi_cli/tools/multiagent/task.py`: 需要从 Kimi 子代理选择工具改成 Bub 风格的“当前 agent 递归运行”工具。
- `src/kimi_cli/soul/`: `KimiSoul`、`DenwaRenji`、runtime state 传播与 `/init` 需要完全按当前活动 session/tape 运行，而不再依赖静态 subagent 层级。
- `src/kimi_cli/agents/` 与 subagent 文档：需要删除 Kimi 私有的 fixed/dynamic subagent 配置与说明。
