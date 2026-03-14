## Context

`kimi-cli` 当前已经具备 Bub-compatible 的 tape/session/fork 运行时基础，但远程 Telegram 等 IM 场景仍主要围绕 `kimi channel` 展开：内建 listener 接收入站消息，长生命周期 worker 持续维持 Agent 运行，再由 channel adapter 负责回发文本。这条路径的问题不是“实现得不够好”，而是它继续把 Kimi 定义成一个 IM framework，而不是一个可被外部系统唤醒的 AI-native runtime。

目标方向与 Bub 当前实践一致，但比 Bub 的迁移期 fallback 更激进：容器/Docker 只负责启动固定位置的 `startup` 脚本；脚本、cron、外部 poller 或其他 Agent 负责拉取 Telegram API 并用现有 CLI 的 one-shot 调用约定驱动 `kimi-cli`；Agent 自己通过 Telegram skill 决定何时发文本、图片、贴纸或 reaction。`tape/session` 继续承载长期身份和记忆，`kimi channel` 则从主路径退场，后续直接删除。Telegram 的消息处理复杂度不再放入 `src/`，而是下沉到工作区或部署层，例如 `workspace/telegram/`。

这是一个跨 CLI、runtime、session、skill、部署文档和迁移策略的交叉改动，因此需要单独设计文档来收敛边界。

## Goals / Non-Goals

**Goals:**

- 为 `kimi-cli` 定义 AI-native remote runtime 主路径：`startup` 协议 + 现有 CLI 的 one-shot 调用约定 + channel skill 出站。
- 明确远程唤醒器与 `kimi-cli` 的边界：外部负责“唤醒”，`kimi-cli` 负责“一次运行”和 tape/session 持续性。
- 让远程入口复用现有 tape-native session 体系，并明确来源驱动的稳定 session id，例如 `telegram--<chat_id>`。
- 让 Telegram 出站能力收敛为 Agent 可直接调用的 skill，而不是框架内置 reply adapter。
- 将 Telegram listener/poller/inbox/offset/retry 等复杂度移出 `src/`，转交给 workspace/deployment 层。
- 为删除 `kimi channel` 提供清晰的迁移顺序与删除边界。

**Non-Goals:**

- 本 change 不实现新的 Telegram 入站框架、webhook server 或新的 channel manager。
- 本 change 不引入全新的长期驻留 worker runtime 来替代 `kimi channel`。
- 本 change 不要求在 `src/` 内提供新的 Telegram poller、debounce、offset 管理器或 channel runtime。
- 本 change 不改变现有 tape primitives、fork overlay 或 Task/subagent 的语义基线；这些仍由既有 `session-memory` change 负责。
- 本 change 不要求在第一阶段就覆盖所有 channel；先以 Telegram 为远程出站参考。
- 本 change 不在 spec 中定义具体 Dockerfile 内容，只定义 runtime 所需的协议和入口。
- 本 change 不把 `web` 路径纳入远程 AI-native runtime 的范围。

## Decisions

### 1. `kimi-cli` 的远程产品定位改为 “tape-native one-shot runtime”，而不是 IM listener framework

决策：

- 远程部署主路径不再围绕 `kimi channel` 这样的内建 listener/server。
- `kimi-cli` 对远程入口暴露的核心能力是：
  - 暴露稳定的 CLI one-shot 调用约定
  - 解析/复用稳定 session id
  - 打开当前 tape 并运行一次 agent loop
  - 允许 Agent 通过 tool/skill 主动对外发消息

原因：

- 这条路径与当前 `session-memory` 的 tape-native runtime 更一致，避免再维护一套“IM 框架负责生命周期、Agent 只负责在框架里回复”的旧心智。
- 一次调用即一次运行，更适合被 Docker、cron、外部 poller、Codex/Claude Code 等驱动。

替代方案：

- 保留 `kimi channel` 为主路径，只在其内部添加 Telegram skill。
- 不采用，因为这样只是在旧框架上补一个更灵活的嘴，耳朵和呼吸机仍然是框架强加的。

### 2. 引入固定位置的 `startup` 协议，由外部脚本驱动远程 Agent 生命周期

决策：

- AI-native remote deployment 通过固定位置的 `startup` 脚本启动。
- `startup` 脚本位于 workspace 约定位置，由容器入口或等价部署包装器读取并执行。
- 脚本本身不属于 `kimi-cli` runtime 内核；它是 runtime 外部的驱动层。
- Telegram 消息处理逻辑推荐位于工作区或部署层目录，例如 `workspace/telegram/`，并允许由 Agent 自己生成和维护。

原因：

- 这样可以把 “如何监听 Telegram/如何调度/何时轮询” 完全交给外部脚本或上层 Agent，而不把这些策略硬编码进 `kimi-cli`。
- `startup` 协议只定义“谁负责驱动我”，不再定义“我必须怎么监听 IM”。

替代方案：

- 继续把 `kimi channel` 当作默认入口，没有脚本时自动 fallback。
- 不采用作为目标态，因为这会让远程主路径继续依赖旧框架，弱化 `startup` 协议的约束力。

### 3. 复用现有 CLI 的非交互 one-shot 调用约定，而不是新增子命令

决策：

- 新远程主路径不新增 `kimi exec` 这类子命令，而是复用现有 CLI 根命令的非交互参数组合。
- 当前约定以 `--print --quiet -S <session_id> -c "<wrapped prompt>"` 为主。
- workspace/deployment 层负责把 Telegram 的 `chat_id`、`sender_id`、reply 关系等远程上下文包装进 prompt 文本。
- 显式 `--session/-S` 在该路径下需要走 open-or-create，确保第一次远程唤醒也能直接进入同一条 session/tape。
- 该入口一次调用只负责一次 agent run，不承担 listener loop 或 session worker 常驻职责。

原因：

- 这样可以保持 `src/` 更小，不再为了远程部署多维护一个命令面。
- 现有 CLI 已经具备一次调用运行一轮 agent 的能力，缺的只是稳定约定与显式 session 语义。
- 把 metadata shaping 留在 workspace，也更符合“复杂度都在 workspace”的边界。

替代方案：

- 新增 `kimi exec` 或其他专用子命令。
- 不采用，因为这会重新扩张 `src/` 的接口面，与当前“保持简单、复用现有 CLI”的方向相反。

### 4. 稳定 session identity 继续复用 `session-memory`，但远程入口必须显式采用来源驱动键

决策：

- 远程 one-shot 调用必须允许外部明确传入来源驱动 session id。
- Telegram 主路径使用 `telegram--<chat_id>` 作为稳定 session id 约定。
- 若外部调用已经提供 `session_id`，runtime 直接使用；若没有，则仅在本地入口上使用既有默认来源键（如 `shell-default`）。

原因：

- 这让 one-shot remote runtime 在多次独立进程启动之间仍然命中同一条 tape，真正具备“同一个 Bot 长期长大”的持续性。
- 该设计与现有 `session-memory` spec 已经确立的“稳定来源身份优先”一致，只是把它从本地 UI 扩展到远程驱动场景。

替代方案：

- 让远程入口继续默认生成随机 session，再靠别的 metadata 回查。
- 不采用，因为这会破坏 tape 复用，退回一次性 bot 心智。

### 5. Telegram 出站能力收敛为 skill，而不是 channel adapter 的自动回复职责

决策：

- 远程 Telegram 出站由 Agent 通过 skill 直接调用 Bot HTTP API 完成。
- skill 需要覆盖高频动作：
  - 发送文本
  - 回复指定消息
  - 发送图片/贴纸
  - 设置 reaction
  - 必要时编辑已有消息
- 框架不再承担“只要收到入站就自动回文本”的默认职责。

原因：

- 这与 Bub 已验证的实践一致：AI 对 HTTP API 调用足够擅长，skill 化后比框架内置消息发送器更灵活。
- 由 Agent 自己决定何时说话，才符合 AI-native 的最小器官模型。

替代方案：

- 保留 Telegram channel adapter 作为唯一出站通路，只在工具层面提供补充。
- 不采用，因为这会继续维持两套并行嘴巴：一套框架自动回，一套 Agent skill 主动发。

### 6. `kimi channel` 作为迁移期兼容层处理，但规格目标明确指向删除

决策：

- spec 的目标态不再要求存在 `kimi channel`，并明确以删除为终点。
- 文档、部署示例和后续 cleanup 应围绕 `startup + one-shot CLI 调用约定 + skill + workspace Telegram driver` 组织。

原因：

- 直接把目标态写清楚，后续删除 `kimi channel` 才不会又被“兼容路径”拖回主路径。

替代方案：

- 让 `kimi channel` 永久存在，只是文档里不再推荐。
- 不采用，因为实现与维护成本仍会留在仓库里，产品语义也会持续分裂。

### 7. Telegram 消息处理复杂度不进入 `src/`，而由 workspace/deployment 层承载

决策：

- Telegram 轮询、filter、mention、debounce、offset、retry 等消息处理复杂度不进入 `src/kimi_cli/`。
- 这些逻辑由工作区或部署层承载，推荐以 `workspace/telegram/` 之类目录放置驱动脚本。
- 该驱动脚本允许由 Agent 在工作区中自行创建和演化。

原因：

- 这样才能避免把 `kimi-cli` 重新拉回 IM framework 心智。
- 不同 bot 的消息处理策略本来就应该可变，不适合作为 runtime 内核的一部分固化。

替代方案：

- 在 `src/` 里保留一个轻量版 Telegram runtime。
- 不采用，因为这会很快重新长回 `kimi channel` 的形状，只是名字变了。

## Risks / Trade-offs

- [外部唤醒器契约过弱] → 用固定 CLI 参数组合与示例 prompt wrapper 降低漂移风险，即便 remote metadata 仍由 workspace 脚本包装。
- [远程部署失去内建 listener 后，样板脚本变多] → 用固定 `startup` 协议和官方示例脚本降低重复劳动。
- [Telegram skill 粒度太低会导致 Agent 容易误用 API] → 同时提供常用高层命令模板与原始 HTTP API fallback 说明。
- [工作区脚本质量参差不齐] → 提供最小 deployment 示例，但不把它升级成内建 framework。
- [删除 `kimi channel` 过快会影响存量部署] → 先交付 startup/one-shot CLI 约定/skill，再删除 channel server 代码和文档。

## Migration Plan

1. 先引入 `startup` 协议与稳定的 one-shot CLI 调用约定，使远程部署可以完全不依赖 `kimi channel`。
2. 增加 Telegram skill 与 workspace/deployment 示例脚本，确保远程 Agent 已经具备完整出站能力与最小消息驱动示例。
3. 更新部署文档，把 AI-native remote runtime 设为默认推荐路径。
4. 删除 `src/kimi_cli/channels/`、`kimi channel` CLI 及其相关配置入口。

回滚策略：

- 若 AI-native runtime 首次发布后发现缺失关键能力，可临时通过 workspace/deployment 示例补足；
- 但不应把 `kimi channel` 恢复为目标架构的一部分。

## Resolved During Implementation

- `startup` 固定路径采用工作区根下的 `startup.sh`，在 Docker 部署中对应容器内的 `/workspace/startup.sh`。该协议由容器 entrypoint 读取并执行，而不是通过新的 `kimi` 子命令承载。
- Telegram workspace driver 的推荐落点采用工作区内的 `telegram/` 目录；示例部署在容器中对应 `/workspace/telegram/`。
- 远程 one-shot 主路径最终定为复用现有 CLI 根命令，而不是新增 `kimi exec`；工作区脚本通过 `--print --quiet -S ... -c ...` 触发一次运行。
