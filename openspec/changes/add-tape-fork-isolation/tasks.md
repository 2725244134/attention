## 1. Fork Store 与 TapeService

- [ ] 1.1 在 `src/kimi_cli/tape/store.py` 中实现 Bub 风格 `ForkTapeStore` overlay，并支持 `merge_back` 与 fork-local anchor 查询语义
- [ ] 1.2 在 `src/kimi_cli/tape/service.py` 中接入 `ForkTapeStore`，新增 `fork_tape(...)` 和统一的 session/tape 解析辅助方法
- [ ] 1.3 为 fork overlay、`merge_back=true/false`、以及 fork-local `LAST_ANCHOR` 边界补充单元测试

## 2. 运行时上下文接线

- [ ] 2.1 扩展 `src/kimi_cli/soul/denwarenji.py` 的 `DMail`，暴露当前 `session_id` 与运行时 `state`
- [ ] 2.2 在 `src/kimi_cli/soul/kimisoul.py` 绑定新的 DMail 字段，确保运行期 current session/tape 来自当前 step 而不是静态 root runtime
- [ ] 2.3 更新 tape-native tools 与相关辅助函数，统一从 `DenwaRenji` 读取当前活动运行上下文

## 3. Subagent Session 策略

- [ ] 3.1 保留工具名 `Task`，但把其输入契约改成 Bub 风格的 `prompt/model/session/allowed_tools/allowed_skills`
- [ ] 3.2 删除基于独立 `context_sub_*.jsonl` 文件的 subagent tape 分配逻辑，改为共享 `TapeService` + session 策略 + fork scope 运行 subagent
- [ ] 3.3 让 `Task` 传播当前运行时 `state`，并为 `temp`、`inherit`、自定义 session、`allowed_tools/allowed_skills`、nested subagent inherit 行为补充回归测试

## 4. Helper Runs 与文档

- [ ] 4.1 改造 `/init`，让其复用共享 `TapeService` 与临时 session 策略，而不是手工创建独立临时 store
- [ ] 4.2 更新 `Task`/`/init` 相关工具描述、agent 文档与会话文档，明确“仅名称保留 Kimi，其他行为对齐 Bub”
- [ ] 4.3 运行并收敛针对 tape fork、subagent session 策略、`/init` 隔离路径的 targeted tests
