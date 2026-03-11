## 1. Republic-Aligned Tape Primitives In `kosong`

- [x] 1.1 在 `packages/kosong/src/kosong/contrib/context/tape/` 中新增 `entries.py`、`store.py`、`query.py`、`context.py`、`manager.py` 和导出层，提供 `TapeEntry`、`TapeStore` protocol、`InMemoryTapeStore`、`TapeQuery`、`TapeContext`、`TapeManager`
- [x] 1.2 在 `kosong` 中实现 Bub-compatible 默认 selector，并为 `message`、`tool_call`、`tool_result` 到 prompt `Message[]` 的映射补齐测试
- [x] 1.3 在 `kosong` 中实现 `TapeManager.record_chat()`，统一记录 message、tool_call、tool_result、assistant output、run event 与 `run_id`
- [x] 1.4 在 `kosong` 中新增 tape-aware runtime 入口，使调用方可以直接传入 `tape/context` 发起 step，并在内部完成上下文选择与请求准备
- [x] 1.5 保留现有 `step(history: Sequence[Message])` 作为低阶兼容入口，并为两条入口的行为边界补齐测试

## 2. Bub-Aligned Tape App Layer In `kimi-cli`

- [x] 2.1 在 `src/kimi_cli/` 中新增 `FileTapeStore` 与 `TapeService`，采用 Bub 风格的全局 `tapes/` store、`<tape_name>.jsonl` 文件布局，以及 bootstrap、reset、archive 能力
- [x] 2.2 将 session id、workspace 与 tape 名称/路径的映射收敛到 `kimi-cli` 的 session/tape service 层，不再依赖旧 `context.jsonl`
- [x] 2.3 把 `Context` 改成基于 `TapeService` + `TapeContext` 的薄适配层，删除 checkpoint / revert / `n_checkpoints` / D-Mail 相关接口和调用点
- [x] 2.4 将默认 session 生命周期改成 Bub 风格的稳定来源身份解析：默认启动优先复用稳定 `session_id -> tape` 映射，而不是每次新建 UUID session；同时提供显式新会话入口，并移除默认路径上的 destructive create/truncate 行为

## 3. Tape-Native Runtime Semantics

- [x] 3.1 在 `KimiSoul` / Agent runtime 中改为调用 `kosong` 的 tape-aware runtime 入口与共享的 `TapeManager.record_chat()`，而不是在应用层先手工构造 `Message[]`
- [x] 3.2 在现有 CLI/slash 路径中接入 handoff/reset/query 能力，暂不实现 Bub 风格 internal command
- [x] 3.3 让 `handoff` 接受并持久化调用方提供的可选 `summary/state`，并确保 handoff service 本身不承担总结生成职责
- [x] 3.4 删除旧 `/compact` 命令与自动 compaction fallback，不保留 compatibility shim，并把缩短上下文的用户路径统一收敛到 `handoff + anchor`
- [x] 3.5 为 `handoff/info/search/reset` 注册 Bub-compatible `tape.*` agent tools，并提供当前活动 tape 的运行时上下文通道
- [x] 3.6 对齐 `tape.info`、`tape.search` 与 Bub 的默认显示契约，并让 `/tape:info`、`/tape:anchors`、`/tape:search` 在共享同一字段语义的前提下使用适合 CLI 的列表 / 结构化展示，而不是继续使用历史私有输出样式

## 4. Adjacent Runtime Integration

- [x] 4.1 改造 debug、shell 和 replay 主路径，使它们通过同一套 tape-native 抽象读取上下文与状态，并正确处理 `/reset` 后的基线变化
- [x] 4.2 在 `kimi-cli` 的 `FileTapeStore` 中复制 Bub 的搜索策略，包括子串匹配与 `rapidfuzz` 模糊匹配，并补齐对应测试
- [x] 4.3 明确当前 change 不实现 fork / merge-back / subagent tape 隔离，并把相关实现留给 `add-tape-fork-isolation`
- [x] 4.4 调整 shell/print/wire/acp 等入口的默认 session 解析与帮助文案，使其不再默认创建新 session，并为显式新 session / 显式切换 session 补齐集成测试

## 5. Validation And Documentation

- [x] 5.1 为 `kosong` tape primitives、tape-aware runtime 入口、`TapeManager.record_chat()`、默认 selector、`FileTapeStore` 和现有 tape-native commands 补齐单元测试与集成测试
- [x] 5.2 更新中英文会话与命令文档，说明全局 `tapes/` store 布局、现有 CLI/slash 入口、Bub-compatible 搜索与 handoff 语义，以及不再提供 backward compatibility
- [x] 5.3 更新 session/启动文档，明确“默认复用稳定 session”与“显式新会话”的新用户路径，并删除“默认新 session + --continue”作为主心智的描述
