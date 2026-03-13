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

### Requirement: The runtime SHALL expose a dedicated CLI one-shot execution command
系统 SHALL 提供独立的 CLI 单次执行子命令，供 startup 脚本、外部 poller、cron 或其他 Agent 发起一次独立运行。该命令 MUST 至少显式支持 `session_id`、`prompt`、`channel`、`chat_id`、`sender_id`，而不能仅依赖默认 shell/print UI 入口。更丰富的 metadata 可以通过附加参数或结构化输入扩展，但该命令一次调用只负责一次 agent run。

#### Scenario: External poller invokes the CLI one-shot command with Telegram metadata
- **WHEN** 外部 Telegram poller 拉取到一条新消息并调用 one-shot exec
- **THEN** 它可以把 `session_id`、`chat_id`、`message_id`、用户标识与消息内容一起传给 runtime
- **THEN** runtime 会在该次调用内完成一次完整的 agent run
- **THEN** 调用结束后该次运行结束，而不是继续维持常驻 listener loop

#### Scenario: CLI one-shot command is independent from print or wire UI
- **WHEN** 远程部署需要调用一次 Agent 运行
- **THEN** 它会调用专用的 CLI one-shot 子命令
- **THEN** 它不会要求通过 `--print --prompt` 或 `--wire` 这类 UI/协议模式间接达成

#### Scenario: One-shot execution can be extended for media-rich input
- **WHEN** 外部调用需要处理图片、贴纸或其他媒体输入
- **THEN** one-shot 子命令可以通过扩展参数或结构化输入接收这些媒体及其 metadata
- **THEN** runtime 不需要调用方先把所有上下文都压扁成单段 prompt 文本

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
系统 SHALL 允许远程部署完全不启用内建 channel server、channel runner 或 Telegram listener。只要存在 startup 脚本和 one-shot exec 入口，系统 MUST 能完成远程消息处理与 Agent 响应。

#### Scenario: Remote deployment runs without `kimi channel`
- **WHEN** 远程部署环境中没有启动 `kimi channel`
- **THEN** 外部 startup/poller 仍然可以通过 one-shot exec 驱动 `kimi-cli`
- **THEN** session/tape 仍然会按既有规则持续复用
- **THEN** Agent 仍然可以通过 channel skill 对外发消息

### Requirement: Telegram inbound processing SHALL live outside the runtime source tree
系统 SHALL 不在 `src/kimi_cli/` 内继续承载 Telegram inbound processing 的复杂度。Telegram 的轮询、filter、mention、debounce、offset、retry 与调度逻辑 MUST 位于 workspace 或 deployment 层脚本中，而不是作为新的内建 channel runtime 保留在源码主树内。

#### Scenario: Workspace Telegram driver owns the inbound loop
- **WHEN** 一个 Telegram 部署需要监听和处理入站消息
- **THEN** 该入站循环由 workspace/deployment 层脚本负责
- **THEN** 该脚本会调用 CLI one-shot 子命令唤醒 `kimi-cli`
- **THEN** `src/kimi_cli/` 不会重新引入新的 Telegram listener framework
