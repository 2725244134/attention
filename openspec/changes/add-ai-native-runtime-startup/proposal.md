## Why

当前 `kimi-cli` 已经拥有 Bub 风格的 tape/session 运行时基础，但远程 IM 入口仍然主要依赖 `kimi channel` 及其内建 listener/worker 流程。这条路径会继续把 Kimi 定义成一个 bot framework，而不是一个可被外部唤醒器驱动、由 Agent 自己决定如何“听”和“说”的 one-shot runtime。

我们现在需要把 `kimi-cli` 的主路径收敛到更接近 Bub 当前实践的 AI-native 形态：容器或外部调度器只负责唤醒 Agent，workspace 脚本通过现有 CLI 的单次执行约定运行它，Agent 再通过 channel skill 直接调用 Telegram HTTP API 发消息，而长期身份与记忆继续由稳定 session id 和 tape 承载。

## What Changes

- 新增 **AI-native runtime startup** 主路径：
  - 定义 workspace 固定位置的 `startup` 协议，由容器启动时读取并执行；
  - 文档化并稳定现有 CLI 的单次执行约定，供 `startup` 脚本、cron、外部 poller 或其他 Agent 驱动；
  - 明确 `kimi-cli` 的主定位是 tape-native one-shot agent runtime，而不是 IM listener framework。
- 新增 Telegram 出站 skill 能力：
  - 允许 Agent 直接通过 Telegram Bot HTTP API 发送文本、图片、贴纸、reaction 等消息；
  - 默认响应策略由 prompt/skill 决定，而不是由框架内建 reply path 强制规定。
- 明确 Telegram 消息处理不再由 `src/` 内的 channel framework 提供，而是由 workspace/deployment 层的脚本负责；推荐以 `workspace/telegram/` 这类目录承载轮询、去重、offset、重试等逻辑。
- 将 `kimi channel` 及 `src/kimi_cli/channels/` 明确移出目标架构，并在实现阶段删除。
- 修改 session/tape 语义文档，使其覆盖 AI-native 远程入口所需的稳定 session 约定，例如 `telegram--<chat_id>`。
- **BREAKING**：`kimi-cli` 的远程交互主路径将不再以 `kimi channel` 为中心，且 `kimi channel` 将被移除。

## Capabilities

### New Capabilities
- `ai-native-runtime`: 定义 `startup` 协议、基于现有 CLI 的单次执行约定、channel skill 出站模型，以及远程入口迁移到 workspace/deployment 外部唤醒器的运行时契约。

### Modified Capabilities
- `session-memory`: 补充 AI-native 远程入口下的稳定 session identity 语义，明确如 `telegram--<chat_id>` 这类来源驱动 session id 与 tape 复用规则。

## Impact

- `src/kimi_cli/cli/`：需要稳定非交互 one-shot 调用约定，并让显式 session 复用现有 runtime 主路径。
- `src/kimi_cli/app.py`、`src/kimi_cli/session.py`、`src/kimi_cli/tape/`：需要支撑来源驱动的稳定 session 复用。
- `src/kimi_cli/skills/` 或等价 skill 目录：需要新增 Telegram 出站 skill 及其脚本/说明。
- `src/kimi_cli/channels/`：当前 `kimi channel`、Telegram listener、runner/inbox 路径将退出目标架构，并在实现阶段删除。
- workspace / deployment 示例：需要提供 `startup` 协议、`workspace/telegram/` 驱动脚本与 Docker 使用说明。
