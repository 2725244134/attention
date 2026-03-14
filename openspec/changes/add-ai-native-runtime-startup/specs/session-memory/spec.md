## MODIFIED Requirements

### Requirement: Default session identity SHALL be stable across runtime restarts
系统 SHALL 将默认 session identity 视为来源驱动的稳定键，而不是“每次启动进程都新建一个 UUID session”。对于未显式指定 session 的主路径，系统 MUST 优先解析稳定的默认 session id，再通过 `workspace + session_id` 映射到同一条 tape。显式新会话 MUST 成为单独入口。对于 AI-native 远程入口，外部调用方 MUST 能显式传入来源驱动的稳定 session id；当该来源是 Telegram 时，session id 约定 MUST 为 `telegram--<chat_id>`，并在重复 one-shot CLI 调用中持续命中同一条 tape。

#### Scenario: Default shell startup reuses the same session
- **WHEN** 用户在同一工作目录中重复启动默认 shell/CLI 主路径，且没有显式指定新 session
- **THEN** 系统会解析出同一个稳定的默认 session id
- **THEN** 系统会复用同一条 tape，而不是因为重启进程就创建新的 UUID session

#### Scenario: Explicit new session creates a fresh tape
- **WHEN** 用户显式请求创建新会话
- **THEN** 系统会生成新的 session id
- **THEN** 系统会把该新 session id 映射到新的 tape
- **THEN** 旧 session/tape 仍然保留，不会被隐式截断

#### Scenario: Default startup must not truncate an existing tape
- **WHEN** 默认启动路径命中了一个已存在的稳定 session id
- **THEN** 系统会打开已有 tape 并继续使用它
- **THEN** 系统不会沿用旧的 destructive create 语义去清空该 tape

#### Scenario: Repeated Telegram one-shot CLI calls reuse the same remote tape
- **WHEN** 外部 Telegram poller 多次以同一个 `chat_id` 调用 AI-native one-shot CLI 主路径
- **THEN** 它们会解析出相同的 `telegram--<chat_id>` session id
- **THEN** 这些调用会持续复用同一条 tape
- **THEN** 系统不会因为每次都是独立进程调用就隐式创建新的随机 session

#### Scenario: Caller-provided remote session id overrides local defaults
- **WHEN** AI-native 远程入口已经显式传入 `session_id`
- **THEN** runtime 会直接使用该 session id
- **THEN** 它不会再回退到本地 UI 默认来源键，例如 `shell-default` 或 `wire-default`
