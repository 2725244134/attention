## Why

当前项目的会话状态仍然建立在线性 `context.jsonl`、checkpoint 和 `/compact` `/clear` 这类命令之上。这套模型天然偏向“重写一段 history”，而不是“操作一条 append-only tape”，因此很难和 Republic/Bub 的 anchor、handoff、search 心智模型对齐。

既然方向已经明确为“不做 backward compatibility、直接把 Context 换成 Tape”，本次就应该尽量直接复用 Republic/Bub 已经验证过的分层：

- `kosong` 对齐 Republic，负责 `TapeEntry`、`TapeStore`、`InMemoryTapeStore`、`TapeQuery`、`TapeContext`、`TapeManager`
- `kimi-cli` 对齐 Bub，负责 `FileTapeStore`、`TapeService`、session 映射、slash commands、runtime 集成

## What Changes

- 在 `kosong` 中引入 Republic 风格的 tape primitives，并把 `TapeManager.record_chat()` 与 `TapeContext.select` 下沉到共享抽象层。
- 在 `kosong` 中新增 tape-aware runtime 入口，让上层运行时可以直接传入 `tape/context`，而不是先在应用层手工拼出 `Message[]`。
- 在 `kimi-cli` 中引入 Bub 风格的 `FileTapeStore`、`TapeService` 和 session -> tape 映射，让全局 `tapes/` 目录中的 file-backed tape 成为 session 上下文的唯一持久化来源。
- 将 `kimi-cli` 的默认 session 生命周期改成 Bub 风格的“稳定 session identity 驱动 tape 复用”模型：默认启动优先复用来源稳定的 session id，而不是每次新进程都生成新的 UUID session；只有显式新建时才创建新的 session/tape。
- 把上下文恢复规则改成 Bub-compatible 的 “latest anchor boundary + tail”，并用共享 selector 把 `message`、`tool_call`、`tool_result` 重建为 prompt `Message[]`。
- 把 reset/search 改成 tape-native 操作；其中 `handoff` 对齐 Bub/Republic：由调用方提供 summary/state，服务负责把它们作为新的 anchor 落盘。上下文边界切换统一收敛到 `handoff + anchor`，旧 `/compact` 不再保留为手动命令或自动 fallback。当前 change 将对齐 Bub 暴露 `tape.handoff`、`tape.info`、`tape.search`、`tape.reset` 这组 agent tools，但暂不实现 Bub 式 internal cmd 暴露；默认显示契约以 agent tools 对齐 Bub 为准，CLI slash 允许在保持同一语义字段的前提下做更适合终端阅读的轻量展示，例如把 `/tape:info` 渲染成列表。
- 保留现有 shell / wire / web / ACP 外壳，不引入 Bub hook framework；fork/merge-back 隔离留给独立的 `add-tape-fork-isolation` change。

## Capabilities

### New Capabilities
- `session-memory`: 为 Kimi Code CLI 提供 Republic/Bub 风格的 tape-native session 上下文模型，包括 tape primitives、tape-aware runtime entry、turn recording、prompt selector、global file-backed tape storage、anchor/handoff、reset、tape 查询，以及 Bub-compatible `tape.*` agent tools 与查询输出格式。

### Modified Capabilities
- 无

## Impact

- 受影响代码主要包括 `packages/kosong/src/kosong/contrib/context/tape/`、`src/kimi_cli/session.py`、`src/kimi_cli/soul/context.py`、`src/kimi_cli/soul/kimisoul.py`、`src/kimi_cli/soul/slash.py`、新的 `src/kimi_cli/tape/` 目录、`src/kimi_cli/ui/shell/debug.py`、`src/kimi_cli/ui/shell/replay.py` 以及对应测试。
- CLI/session 语义会进一步向 Bub 靠拢：默认 session 解析不再以“新建 UUID session”为主，而改为按来源身份解析稳定 session id，再映射到 tape；显式新会话将成为单独入口。
- `tool_call` / `tool_result` 会在第一阶段就以独立 tape entry 形式持久化，并通过共享 selector 重建 prompt messages。
- `kimi-cli` 主运行时会优先迁移到 `kosong` 的 tape-aware 入口，不再把“先计算 `Message[]` 再调用 step”作为长期主路径。
- session 历史会改为落在全局 `tapes/` store 中的独立 tape 文件；旧的 checkpoint / revert / D-Mail / `/compact` / `/clear` 语义会被直接删除，不保留 fallback。
- 搜索行为会直接对齐 Bub 的 file-backed 实现；fork / merge-back / subagent tape 隔离不在本次范围内。
