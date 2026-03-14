## ADDED Requirements

### Requirement: Remote deployments SHALL be bootstrapped through a fixed startup protocol
系统 SHALL 为 AI-native 远程部署定义固定位置的 `startup` 协议。远程容器或等价部署包装器 MUST 在启动时读取该固定位置的 startup 脚本，并由该脚本负责驱动后续的远程消息拉取、调度或单次执行调用，而不是要求 `kimi-cli` 自身内建并启动 IM listener framework。

#### Scenario: Container startup executes the workspace startup script
- **WHEN** AI-native remote deployment 启动一个工作区容器
- **THEN** 部署入口会读取约定固定位置的 startup 脚本
- **THEN** 该脚本会成为该容器内驱动 Agent 的主入口
- **THEN** `kimi-cli` 不会要求必须先启动内建 channel server 才能处理远程任务

#### Scenario: Startup script drives remote polling outside the runtime core
- **WHEN** startup 脚本需要从 Telegram API、cron 或其他外部系统拉取待处理事件
- **THEN** 拉取、去重、调度与重试逻辑由脚本或外部系统负责
- **THEN** `kimi-cli` 只作为被调用的一次运行内核参与

### Requirement: The runtime SHALL support one-shot execution through the existing CLI
系统 SHALL 通过现有 CLI 根命令提供稳定的单次执行调用约定，供 startup 脚本、外部 poller、cron 或其他 Agent 发起一次独立运行。该约定 MUST 支持显式 `session_id`，并允许调用方通过非交互参数组合触发一次 agent run。对于 Telegram 这类远程来源，workspace driver 可以把 `chat_id`、`sender_id` 等 metadata 包装进 prompt 文本；运行时内核不要求再新增独立 IM 子命令。

#### Scenario: External poller invokes the existing CLI with a Telegram session id
- **WHEN** 外部 Telegram poller 拉取到一条新消息，并以 `--print --quiet -S telegram--<chat_id> -c "<wrapped prompt>"` 调用现有 CLI
- **THEN** 它可以把稳定的 `session_id` 与包装后的远程上下文一起传给 runtime
- **THEN** runtime 会在该次调用内完成一次完整的 agent run
- **THEN** 调用结束后该次运行结束，而不是继续维持常驻 listener loop

#### Scenario: Explicit session is created when the caller provides a new remote identity
- **WHEN** 外部调用方以一个不存在的 `session_id` 触发 one-shot CLI 运行
- **THEN** runtime 会为该 `session_id` 打开或创建对应 session
- **THEN** 它不会因为 session 尚未存在而拒绝本次远程调用

#### Scenario: Workspace driver owns remote metadata shaping
- **WHEN** 外部 driver 需要传入 `chat_id`、`sender_id`、reply 关系或其他远程上下文
- **THEN** 这些上下文由 workspace/deployment 层决定如何包装进 prompt 或辅助文件
- **THEN** `src/kimi_cli/` 不会为了这些上下文重新长出内建 Telegram runtime

### Requirement: Remote outbound communication SHALL be performed through channel skills
系统 SHALL 将远程 channel 出站能力建模为 Agent 可主动调用的 skill，而不是框架内建的自动回复路径。对于 Telegram，系统 MUST 提供能够调用 Telegram Bot HTTP API 的 skill，使 Agent 可以自主发送文本、图片、贴纸、reaction，以及必要时编辑消息或对指定消息回复。

#### Scenario: Agent sends a normal Telegram reply through the skill
- **WHEN** Agent 在一次 Telegram 来源的运行中决定需要回复用户
- **THEN** 它会通过 Telegram skill 调用 Bot HTTP API 发出消息
- **THEN** 回复行为由该次 prompt 与 skill 调用决定
- **THEN** runtime 不会强制走框架自动回发文本的默认路径

#### Scenario: Agent uses non-text Telegram actions
- **WHEN** Agent 认为发图片、贴纸或 reaction 比纯文本更合适
- **THEN** Telegram skill 支持这些动作对应的 HTTP API 调用
- **THEN** Agent 不需要依赖内建 IM 框架扩展新的消息类型

### Requirement: AI-native remote runtime SHALL not require a built-in channel server
系统 SHALL 允许远程部署完全不启用内建 channel server、channel runner 或 Telegram listener。只要存在 startup 脚本和文档化的 one-shot CLI 调用约定，系统 MUST 能完成远程消息处理与 Agent 响应。

#### Scenario: Remote deployment runs without `kimi channel`
- **WHEN** 远程部署环境中没有启动 `kimi channel`
- **THEN** 外部 startup/poller 仍然可以通过 one-shot CLI 调用驱动 `kimi-cli`
- **THEN** session/tape 仍然会按既有规则持续复用
- **THEN** Agent 仍然可以通过 channel skill 对外发消息

### Requirement: Telegram inbound processing SHALL live outside the runtime source tree
系统 SHALL 不在 `src/kimi_cli/` 内继续承载 Telegram inbound processing 的复杂度。Telegram 的轮询、filter、mention、debounce、offset、retry 与调度逻辑 MUST 位于 workspace 或 deployment 层脚本中，而不是作为新的内建 channel runtime 保留在源码主树内。

#### Scenario: Workspace Telegram driver owns the inbound loop
- **WHEN** 一个 Telegram 部署需要监听和处理入站消息
- **THEN** 该入站循环由 workspace/deployment 层脚本负责
- **THEN** 该脚本会调用文档化的 one-shot CLI 约定唤醒 `kimi-cli`
- **THEN** `src/kimi_cli/` 不会重新引入新的 Telegram listener framework
