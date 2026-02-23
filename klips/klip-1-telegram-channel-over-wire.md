---
Author: "@baiye"
Updated: 2026-02-23
Status: Draft
---

# KLIP-1: Telegram Channel Framework over Wire

## Summary

本 KLIP 定义在 Kimi CLI 中引入 `channel framework`，并以 Telegram 作为首个 channel 实现。

核心策略：

- 对齐 `web runner` 的运行模型（worker + wire）。
- 复用现有 Wire 协议能力，不引入新协议。
- 首版只交付 core flow：入站过滤、会话映射、wire 调度、最终回包、最小恢复能力。

## Background and Motivation

当前 Kimi CLI 已具备：

- `run_soul` 与本地 Wire 消息模型；
- `--wire`（JSON-RPC over stdio）；
- Web 模式中的 worker 生命周期编排。

但缺少面向 IM 平台（Telegram/Discord 等）的统一接入层。若直接在现有 CLI/UI 代码中增加 Telegram 逻辑，会导致平台语义与核心 agent loop 强耦合，不利于后续扩展。

目标是将 Telegram 作为 `channel framework` 的第一站，在不改变核心协议的前提下，建立可扩展的 channel 架构边界。

## Goals

- 新增 channel 抽象层，统一平台接入行为边界。
- 以 Telegram 落地首个 channel adapter。
- 运行时使用 worker + wire（对齐 web 思路，简化实现）。
- 会话映射采用稳定键：`telegram:<chat_id>`。
- 同 chat 串行、跨 chat 并行。
- 首版支持可靠错误恢复（worker 异常重建、超时返回可读错误）。

## Non-Goals

- 不修改 Wire 协议（`initialize/prompt/cancel/replay` 语义不变）。
- 不在首版实现 Telegram 媒体下载/转写链路。
- 不在首版实现 Telegram 交互式 approval（按钮/回调）。
- 不在首版实现 replay 消费与历史重建。

## High-Level Architecture

分层如下：

```text
Telegram Platform
    |
    v
TelegramChannelAdapter
    |
    v
ChannelRuntime (routing + per-session serialization + worker lifecycle)
    |
    v
WireClient (JSON-RPC over stdio)
    |
    v
Worker Process (KimiCLI.run_wire_stdio)
    |
    v
KimiSoul / run_soul
```

关键边界：

- `ChannelAdapter` 只处理平台语义，不处理 agent 状态机。
- `ChannelRuntime` 只处理路由与并发，不处理平台 API 细节。
- `WireClient` 只处理协议交互，不包含业务策略。

## Detailed Design

### 1) Session Mapping

Telegram 入站消息映射规则：

- `session_id = f"telegram:{chat_id}"`
- 首版不引入 thread 维度（后续可扩展 `telegram:<chat_id>:<thread_key>`）。

行为约束：

- 每次收到消息先查找该 session_id。
- 不存在则创建同名 session。
- 同 chat 始终复用同一 session，上下文连续。

### 2) Concurrency Model

- 同 `session_id` 串行：每 chat 一个执行队列（或互斥锁）。
- 跨 `session_id` 并行：不同 chat 可并行执行。
- `ChannelRuntime` 维护 `session_id -> worker_handle` 映射。
- worker 空闲超时可回收，下一条消息按需重建。

### 3) Worker and Wire Flow

单次请求时序：

1. Adapter 接收 Telegram 消息并通过过滤策略。
2. Runtime 路由到对应 `session_id`。
3. Runtime 确保 worker 可用（无则启动）。
4. WireClient 发送 `prompt` 请求。
5. 持续消费 `event`，聚合输出。
6. 收到 `prompt` result 后结束该轮，并回包 Telegram。

首版策略：

- `initialize` 可选（建议发送，获取 slash command/capability 信息用于日志）。
- `prompt` 必需。
- `cancel` 在超时/中断时可触发。
- `replay` 不使用。

### 4) Telegram Policy

首版默认策略：

- 群聊仅在 `mention/reply` 时触发。
- 允许 `allow_from` / `allow_chats` 白名单控制。
- 回包仅发送最终文本（final-only）。
- typing indicator 在执行期间开启，结束后关闭。

输出策略：

- 首版按 final-only 返回文本，不做中间流式推送。
- 文本超长时按 Telegram 限长分片发送。

### 5) Approval Strategy

首版采用简化策略：

- worker 运行时使用 `yolo=true`。
- 不做 Telegram 交互审批通道。

说明：

- 该策略可避免远程 channel 场景下的悬挂审批死锁。
- 后续若需要交互审批，可在 channel 层增加 `request/response` 映射。

### 6) Error Handling and Recovery

必须覆盖以下场景：

- worker 异常退出：当前请求失败并返回可读提示；worker 标记失效。
- worker 启动失败：快速失败并记录日志上下文（session_id/chat_id）。
- prompt 超时：发送超时提示，允许用户重试。
- Telegram 发送失败：重试有限次数并记录告警。

## Public Interface Changes

### CLI

新增 UI 模式入口（与现有 UI 模式互斥）：

- `--telegram`

路由行为：

- 在 CLI mode dispatch 中新增 `case "telegram"`。
- 调用 `KimiCLI.run_telegram(...)`。

### Config

在配置模型中新增 channel 配置（字段名示意）：

```toml
[channels.telegram]
enabled = false
token = ""
allow_from = []
allow_chats = []
group_policy = "mention_reply"
idle_timeout_seconds = 900
max_workers = 64
```

约束：

- `group_policy` 默认 `mention_reply`。
- `max_workers` 必须有上限保护。

### New Modules (Proposed)

- `src/kimi_cli/channels/base.py`
- `src/kimi_cli/channels/telegram.py`
- `src/kimi_cli/channels/runtime.py`
- `src/kimi_cli/channels/wire_client.py`
- `src/kimi_cli/channels/__init__.py`

## Runtime Contracts

### ChannelAdapter Contract

- `start() -> None`
- `stop() -> None`
- `send_text(chat_id: str, text: str, *, reply_to: str | None = None) -> None`
- `on_message(callback: Callable[[InboundChannelMessage], Awaitable[None]]) -> None`

### ChannelRuntime Contract

- `handle_inbound(message: InboundChannelMessage) -> None`
- `acquire_session_executor(session_id: str) -> SessionExecutor`
- `ensure_worker(session_id: str) -> WorkerHandle`
- `reap_idle_workers() -> None`

### WireClient Contract

- `initialize(...) -> InitializeResult | None`
- `prompt(user_input: str | list[ContentPart], timeout_s: int) -> PromptResult`
- `cancel() -> None`

## Test Plan

### Unit Tests

- `session_id` 映射正确性（私聊/群聊）。
- 入站过滤策略（allowlist、mention/reply）。
- 同 chat 串行、跨 chat 并行约束。
- worker 崩溃与重建逻辑。
- 超时与取消路径。

### Integration Tests

- mock wire worker，验证端到端 `prompt -> result -> telegram send`。
- 多 chat 并发压力测试（队列不串扰）。
- idle 回收后重建可用性。

### Manual Verification

- 启动 telegram 模式，验证私聊问答闭环。
- 群聊仅 mention/reply 触发。
- 人工 kill worker 后自动恢复。

## Rollout Plan

### Phase 1

- 落地 channel 抽象与 runtime 骨架。
- 实现 WireClient 最小能力（prompt/cancel）。

### Phase 2

- 实现 Telegram adapter core flow。
- 接入 CLI 与配置开关。

### Phase 3

- 加入恢复策略与可观测日志。
- 补齐测试与文档。

## Risks and Mitigations

- 风险：worker 数失控导致资源压力。
  - 缓解：`max_workers` 上限 + idle 回收。
- 风险：同 chat 高频消息导致排队时延高。
  - 缓解：队列长度与超时策略、可选丢弃策略。
- 风险：Telegram API 限流。
  - 缓解：发送退避重试 + 分片发送。

## Compatibility

- 不影响现有 `shell/print/acp/wire/web` 行为。
- Telegram 功能默认关闭（`enabled=false`）。
- 仅开启 Telegram 配置时生效。

## Open Questions

- 是否在 Phase 2 引入 thread 级 session 映射。
- 是否允许 per-chat 覆盖 yolo 策略。
- 是否在后续版本支持 request 映射到 Telegram approval 交互。

