## Context

`add-tape-memory-system` 为 Kimi Code CLI 引入了 tape-native slash commands 与 agent tools。slash 路径使用 `/tape:*` 命名，没有 provider 兼容问题；agent tools 则采用了 Bub 风格的 dotted 名称（`tape.info` 等）。

当前 `packages/kosong` 的 OpenAI/Kimi provider 适配层会把 `tool.name` 原样写进 function schema。由于 OpenAI-compatible function calling 禁止 `.`，一旦当前 agent 暴露 tape tools，请求就会在 provider 校验阶段报 400。

这次变更的目标是用最小代价修复 provider 兼容性，而不是把 Bub 的 model-facing rename layer 完整迁进来。

## Goals / Non-Goals

**Goals:**

- 让 tape agent tools 的 function name 满足 OpenAI-compatible provider 的命名限制
- 保留现有 slash command 的 `/tape:*` 命名空间
- 以最小改动完成修复，不引入新的 tool-name mapping layer

**Non-Goals:**

- 本次不实现 Bub 的 model-facing rename / logical-name duality
- 本次不修改 slash command 名称与行为
- 本次不扩展到除 tape tools 之外的其它 dotted tool names

## Decisions

### 1. 直接重命名 tape agent tools，而不是补映射层

决策：

- 直接把 4 个 tape agent tools 的真实名字改为 provider-safe 的 underscore 形式：
  - `tape.info` -> `tape_info`
  - `tape.search` -> `tape_search`
  - `tape.handoff` -> `tape_handoff`
  - `tape.reset` -> `tape_reset`

原因：

- 这是当前仓库里改动面最小的修法
- 不需要改 `packages/kosong` provider seam
- 不需要在 `KimiToolset` 中引入新的双向名字映射逻辑

替代方案：

- 保留 dotted logical names，并在 model-facing schema 中重写为 underscore names
- 不采用，因为当前 `KimiToolset` 的导出与执行路径共享同一套名字表，这会额外引入 reverse resolve 或 tool clone 逻辑，改动面更大

### 2. slash command 继续保留 `tape` 命名空间

决策：

- `/tape:info`、`/tape:anchors`、`/tape:search` 继续保留不变
- `/handoff`、`/reset` 也继续保留不变

原因：

- slash 命令不受 provider function name 校验约束
- `tape` 命名空间主要面向 CLI 用户，保留它可以维持现有用户心智

### 3. 文档与测试以“agent tool 改名、slash 不变”为唯一边界

决策：

- agent customization 文档中的 tape tool 名称改成 underscore 形式
- slash 文档中的 `/tape:*` 继续保持当前写法
- 测试快照与默认 agent 断言统一更新为新的 tool names

原因：

- 这样可以明确地区分 provider-facing tool surface 与 CLI slash surface，避免后续再次把两者混在一起

## Risks / Trade-offs

- [Risk] 这会偏离 Bub 当前对外展示的 dotted tool 名称
  → Mitigation: 本次明确把目标定为 provider-safe minimal fix，而不是 Bub UI 命名的完全复制

- [Risk] 文档中同时存在 `tape_*` 和 `/tape:*` 两套表面，用户可能暂时混淆
  → Mitigation: 在 agent 文档中明确说明 underscore 形式是 agent tool 名，slash 路径继续使用 `/tape:*`

- [Risk] 未来如果还要引入其它 dotted tool names，会再次遇到同类问题
  → Mitigation: 当前先只修复 tape tools；若后续 dotted names 普遍化，再单独引入统一的 model-facing rename layer

## Migration Plan

1. 更新 OpenSpec，明确 agent tool 与 slash 的命名边界
2. 重命名 4 个 tape tools，并更新工具注册代码
3. 更新默认 agent、文档与测试快照
4. 运行 targeted tests 与 lint，确认 provider-safe naming 修复没有引入回归

## Open Questions

- 无
