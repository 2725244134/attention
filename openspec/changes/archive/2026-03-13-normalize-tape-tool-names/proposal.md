## Why

当前 tape agent tools 使用了 Bub 风格的 dotted 名称（如 `tape.info`），但实际接入的 OpenAI-compatible provider 要求 function name 只能包含字母、数字、下划线和短横线，导致请求在 provider 校验阶段直接返回 400。现在需要用最小改动修复 provider 兼容性，同时保留现有 slash 的 `tape` 命名空间。

## What Changes

- **BREAKING** 将 agent-facing tape tools 的名字从 `tape.info`、`tape.search`、`tape.handoff`、`tape.reset` 改为 `tape_info`、`tape_search`、`tape_handoff`、`tape_reset`
- 保留现有 `/tape:info`、`/tape:anchors`、`/tape:search`、`/handoff`、`/reset` slash command，不改用户侧命令面
- 更新工具注册、默认 agent 文档、相关测试与快照，使其与新的 provider-safe tool names 一致

## Capabilities

### New Capabilities

<!-- None. -->

### Modified Capabilities

- `session-memory`: 调整 tape-native agent tools 的公开命名契约，使其对 provider 安全，同时保留 slash 的 `tape` 命名空间

## Impact

- 受影响代码：`src/kimi_cli/tools/tape/`、`src/kimi_cli/tools/__init__.py`
- 受影响测试：默认 agent、tape tool、KimiSoul tape tool 相关测试
- 受影响文档：agent 定制文档中列出的可用 tape tools 名称
