## 1. AI-Native Startup And One-Shot Runtime

- [ ] 1.1 定义并实现固定位置的 `startup` 协议读取逻辑，以及对应的部署/入口约定
- [ ] 1.2 在 `src/kimi_cli/cli/` 中新增独立 one-shot 子命令，使外部脚本可显式传入 `session_id`、prompt、`channel`、`chat_id`、`sender_id`
- [ ] 1.3 将 one-shot exec 接入 `src/kimi_cli/app.py` / runtime 主路径，确保一次调用只执行一次 agent run，不复用 `kimi channel` worker 协议

## 2. Remote Session And Tape Integration

- [ ] 2.1 扩展远程调用的 session 解析逻辑，支持显式来源驱动 session id，并明确 `telegram--<chat_id>` 的稳定约定
- [ ] 2.2 确保 AI-native one-shot 调用复用现有 `Session` / `TapeService` / `Context.restore()` 语义，不会因独立进程重复启动而新建随机 session 或截断 tape
- [ ] 2.3 为远程 one-shot session 复用补齐测试，覆盖重复 Telegram 调用、显式 `session_id` 覆盖本地默认值、以及已有 tape 的 open-or-create 语义

## 3. Telegram Outbound Skill

- [ ] 3.1 新增 Telegram skill 目录与说明文档，定义文本、回复、图片、贴纸、reaction、编辑消息等常用出站动作
- [ ] 3.2 实现 Telegram skill 所需的脚本或等价辅助资源，直接通过 Telegram Bot HTTP API 发起请求
- [ ] 3.3 更新默认 agent / 相关提示词或文档，使 Telegram 来源运行优先通过 skill 出站，而不是依赖框架内建自动回复路径

## 4. Workspace Telegram Driver And Deployment Example

- [ ] 4.1 提供 workspace/deployment 层最小示例，展示 `startup.sh` 如何调用 one-shot 子命令
- [ ] 4.2 提供 `workspace/telegram/` 风格的示例驱动脚本，覆盖 Telegram 拉取、session_id 映射、以及调用 `kimi-cli`
- [ ] 4.3 在文档中明确 Telegram inbound processing 属于 workspace/deployment 层，而不是 `src/kimi_cli/`

## 5. Channel Framework Removal

- [ ] 5.1 更新部署文档与使用说明，将 `startup + one-shot 子命令 + Telegram skill + workspace driver` 设为远程主路径
- [ ] 5.2 停用并删除 `kimi channel` CLI、`src/kimi_cli/channels/` 及其相关配置/文档入口
- [ ] 5.3 补齐回归测试与文档校验，确认删除 `kimi channel` 后 AI-native 远程主路径仍可正常工作
