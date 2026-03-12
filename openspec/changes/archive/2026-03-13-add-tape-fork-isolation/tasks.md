## 1. Fork Store 与 TapeService

- [x] 1.1 在 `src/kimi_cli/tape/store.py` 中实现 Bub 风格 `ForkTapeStore` overlay，并支持 `merge_back` 与 fork-local anchor 查询语义
- [x] 1.2 在 `src/kimi_cli/tape/service.py` 中接入 `ForkTapeStore`，新增 `fork_tape(...)` 和统一的 session/tape 解析辅助方法
- [x] 1.3 为 fork overlay、`merge_back=true/false`、以及 fork-local `LAST_ANCHOR` 边界补充单元测试

## 2. 运行时上下文接线

- [x] 2.1 扩展 `src/kimi_cli/soul/denwarenji.py` 的 `DMail`，暴露当前 `session_id` 与运行时 `state`
- [x] 2.2 在 `src/kimi_cli/soul/kimisoul.py` 绑定新的 DMail 字段，确保运行期 current session/tape 来自当前 step 而不是静态 root runtime
- [x] 2.3 更新 tape-native tools 与相关辅助函数，统一从 `DenwaRenji` 读取当前活动运行上下文

## 3. Strict Bub Subagent 语义

- [x] 3.1 重写 `src/kimi_cli/tools/multiagent/task.py` 的工具契约：删除 `description/subagent_name`，只保留 `prompt/session/model/allowed_tools/allowed_skills`
- [x] 3.2 让 `Task` 不再从 `LaborMarket` 或 agent spec 选择另一个子代理类型，而是从当前 `DenwaRenji.state` 获取当前 agent 并在新的或继承的 session 上再次运行它
- [x] 3.3 删除或停用 Kimi 私有的 subagent type runtime path：`CreateSubagent`、`agentspec.subagents`、默认 `coder` 子代理配置、以及相关 `LaborMarket` 分支逻辑
- [x] 3.4 重新补齐 `Task` 的回归测试与快照，覆盖 `temp`、`inherit`、自定义 session、`allowed_tools`、`allowed_skills`、以及 nested inherit 的 strict Bub 行为

## 4. Helper Runs、文档与收口

- [x] 4.1 改造 `/init`，让其复用共享 `TapeService` 与临时 session 策略，而不是手工创建独立临时 store
- [x] 4.2 更新 `Task` 工具描述、默认 agent 文档、会话文档与 agent 定制文档，删除“固定/动态子代理”表述，明确 `Task` 只是 Bub 风格 subagent 的 Kimi 命名
- [x] 4.3 运行并收敛针对 strict Bub subagent 语义、helper run 隔离路径、以及删除子代理类型系统后的 targeted tests
