## 1. Spec 与命名边界

- [x] 1.1 更新 OpenSpec，明确 tape agent tools 改为 provider-safe underscore names，slash `/tape:*` 保持不变

## 2. 工具实现与注册

- [x] 2.1 重命名 `src/kimi_cli/tools/tape/__init__.py` 中的 4 个 tape tool names 为 `tape_info`、`tape_search`、`tape_handoff`、`tape_reset`
- [x] 2.2 更新 `src/kimi_cli/tools/__init__.py` 中的工具加载/分支匹配，使其使用新的 tape tool names

## 3. 测试与文档

- [x] 3.1 更新默认 agent、KimiSoul tape tool 与 tape tool 相关测试断言/快照
- [x] 3.2 更新 agent 定制文档中的 tape tool 名称，并明确 slash `/tape:*` 不变
- [x] 3.3 运行 targeted tests 与 lint，确认 provider-safe 命名修复没有引入回归
