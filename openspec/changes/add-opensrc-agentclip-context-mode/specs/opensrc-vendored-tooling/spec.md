## ADDED Requirements

### Requirement: External tool upstreams SHALL be vendored under stable opensrc paths
系统 SHALL 将通过 `opensrc` 引入的第三方工具仓库保存到稳定的 `opensrc/repos/<host>/<owner>/<repo>/` 路径下。对于本 change，系统 MUST 将 `epiral/agent-clip` 与 `mksglu/context-mode` 分别 vendoring 到它们对应的 GitHub 身份路径，以便仓库内存在可审阅、可引用、可同步的本地上游镜像。

#### Scenario: Agent Clip and Context Mode are present under stable paths
- **WHEN** 本 change 完成实现
- **THEN** 仓库中存在 `opensrc/repos/github.com/epiral/agent-clip/`
- **THEN** 仓库中存在 `opensrc/repos/github.com/mksglu/context-mode/`
- **THEN** 这两个路径都直接表达其上游 host / owner / repo 身份

### Requirement: Vendored opensrc upstreams SHALL remain read-only by default
系统 SHALL 将 `opensrc` 中的 vendored upstream 视为默认只读镜像。项目私有的包装脚本、配置、说明文档或适配层 MUST 放在 `opensrc/` 之外；正常项目工作流 MUST 继续遵守 `opensrc/settings.json` 提供的“禁止任意修改 vendored tree”边界。

#### Scenario: Project-side integration is kept outside vendored trees
- **WHEN** 项目需要为 `agent-clip` 或 `context-mode` 增加说明、配置或 wrapper
- **THEN** 这些项目私有文件会放在 `opensrc/` 之外
- **THEN** vendored upstream 目录仍然保持可直接同步的状态
- **THEN** 开发者不会把项目私有改动误写进上游镜像

### Requirement: Opensrc refresh tooling SHALL support nested vendored repository layouts
系统 SHALL 提供能够发现并更新当前嵌套目录布局的 opensrc 刷新工作流。该工作流 MUST 从实际的 `opensrc/repos/` 根目录出发，递归发现 vendored git 仓库，并对每个仓库执行 fast-forward-only 的非破坏性同步语义。

#### Scenario: Refresh workflow discovers nested vendored repos
- **WHEN** 维护者运行 opensrc 刷新工作流
- **THEN** 工作流可以发现现有与新增的 `opensrc/repos/<host>/<owner>/<repo>/` git 仓库
- **THEN** 它会对每个发现到的仓库执行 `git pull --ff-only` 或等价的非破坏性同步
- **THEN** 它不会因为目录层级增加而静默漏掉新 vendored 仓库

### Requirement: The project SHALL document how vendored Context Mode is actually consumed
系统 SHALL 为 vendored `context-mode` 提供项目侧接入说明。该说明 MUST 明确区分“本地上游镜像”和“实际运行中的 Claude Code / MCP 集成”，并至少给出一种官方支持的启用路径，以及该工具在 MCP server、hooks、plugin / slash command 方面的职责边界。

#### Scenario: Developer can distinguish vendored source from installed Context Mode runtime
- **WHEN** 开发者阅读项目中的 vendored tooling 说明
- **THEN** 他们可以分辨 `opensrc/repos/github.com/mksglu/context-mode/` 是源码镜像，而不是自动激活的运行时本体
- **THEN** 他们可以识别至少一种受支持的 `context-mode` 启用方式
- **THEN** 他们可以理解该工具负责的 MCP / hooks / plugin 能力边界

### Requirement: The project SHALL document how vendored Agent Clip is actually consumed
系统 SHALL 为 vendored `agent-clip` 提供项目侧接入说明。该说明 MUST 把 `agent-clip` 描述为独立的 Pinix Clip 工作流与打包产物来源，而不是当前 `kimi-cli` 的内嵌模块，并 MUST 指向其 vendored 源码路径作为构建 / 打包参考来源。

#### Scenario: Developer can distinguish Agent Clip from Kimi core runtime
- **WHEN** 开发者阅读项目中的 vendored tooling 说明
- **THEN** 他们可以识别 `agent-clip` 仍然保留独立的 Pinix Clip 构建 / 安装 / 升级工作流
- **THEN** 他们不会把 `agent-clip` 误解为已经并入 `src/kimi_cli/` 的核心模块
- **THEN** 他们可以定位到对应的 vendored 源码目录作为参考入口
