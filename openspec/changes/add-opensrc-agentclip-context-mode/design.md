## Context

当前仓库已经使用 `opensrc/` 承载外部上游代码镜像，现有内容主要是 `bub` 与 `republic`。这说明项目已经接受“把关键外部依赖当作可审阅源码资产留在仓库里”的治理方式，但它对新工具的接入还没有统一规则。

这次要接入的两个上游仓库形态不同：

- `mksglu/context-mode` 是面向 Claude Code / MCP / hooks 的上下文虚拟化工具链。其官方接入路径以 Claude Code 插件市场安装或 MCP-only 注册为主，并带有 hooks、slash commands 与路由说明文件。
- `epiral/agent-clip` 是一个独立的 Pinix Clip 项目，包含 Go binary、前端 UI、打包产物与 `pinix clip install/upgrade` 工作流。它更像一个邻接 runtime / packaging 参考，而不是当前 `kimi-cli` 的内嵌模块。

另外，仓库现有 `scripts/update-opensrc.sh` 从 `scripts/opensrc/repos` 起跳，和实际的 `/home/cc/Github/attention/opensrc/repos/` 布局不一致；而实际 vendored 路径已经采用 `host/org/repo` 层级，因此刷新逻辑本身也需要被一并纳入设计。

## Goals / Non-Goals

**Goals:**

- 将 `agent-clip` 和 `context-mode` 通过 `opensrc` 纳入仓库，并使用稳定的 `host/org/repo` 路径保存上游镜像。
- 保持 vendored upstream 默认只读，把项目侧文档、包装脚本和配置与上游源码镜像分开。
- 修正 opensrc 刷新工作流，使其能够发现并更新当前嵌套目录布局下的所有 vendored 仓库。
- 明确 `context-mode` 与 `agent-clip` 在项目中的接入边界，避免“源码镜像”和“实际运行依赖”混在一起。

**Non-Goals:**

- 本 change 不把 `context-mode` 或 `agent-clip` 直接嵌入 `src/kimi_cli/` 作为核心运行时代码。
- 本 change 不在第一阶段修改 vendored upstream 源码来适配本项目。
- 本 change 不要求把两个上游项目都纳入主仓库默认构建 / 测试流水线。
- 本 change 不改变 `opensrc/settings.json` 的“默认禁止直接修改 vendored tree”边界。

## Decisions

### 1. 通过 `opensrc/repos/<host>/<owner>/<repo>/` 保存新的上游镜像

决策：

- `agent-clip` 与 `context-mode` 统一落在 `opensrc/repos/github.com/epiral/agent-clip/` 与 `opensrc/repos/github.com/mksglu/context-mode/`。
- 路径直接编码上游 host / owner / repo 身份，不再使用扁平目录名。

原因：

- 当前仓库里的 `bub` / `republic` 已经采用嵌套路径，这样可以避免同名仓库冲突，也更便于后续继续 vendoring 其他来源。
- 路径本身就能表达“这是哪一个上游仓库的镜像”，比额外文档更不容易撒谎。

替代方案：

- 使用 git submodule。
- 只在文档里写远端链接，不落本地镜像。
- 不采用，因为这会偏离仓库已经存在的 opensrc 模式，且降低本地审阅与离线参考价值。

### 2. Vendored upstream 默认保持只读，项目侧接线全部放在 `opensrc/` 外

决策：

- `opensrc/settings.json` 继续维持 `allowFileModifications: false`。
- 如果项目要为 `context-mode` 或 `agent-clip` 增加包装脚本、配置、说明文档或 smoke test，它们必须放在 `opensrc/` 之外，并引用 vendored 源码路径，而不是直接改写上游镜像。

原因：

- 这样可以最大化保留 upstream sync 的可预测性。
- “上游镜像”和“项目私有接线”分开后，后续 diff 才不会变成一锅尸水。

替代方案：

- 直接在 vendored tree 里改 README、补脚本、打补丁。
- 不采用，因为这会让同步上游时频繁冲突，也会模糊哪些内容属于本项目，哪些内容属于上游。

### 3. 刷新工作流必须支持当前嵌套目录布局，并使用非破坏性同步语义

决策：

- 修正 `scripts/update-opensrc.sh` 的根路径定位错误。
- 刷新逻辑应从实际的 `opensrc/repos/` 根目录出发，递归发现 vendored git 仓库，并对每个仓库执行 `git pull --ff-only` 或等价的非破坏性同步。

原因：

- 当前脚本把 `opensrc/` 当成 `scripts/` 的子目录，已经和真实路径脱节。
- 新增更多 vendored 仓库后，如果脚本还依赖扁平目录结构，它会悄悄漏掉仓库；而脚本最擅长的就是沉默地背叛人。

替代方案：

- 手工进入每个目录更新。
- 继续保留当前脚本，只在文档中提醒维护者注意目录结构。
- 不采用，因为这会把同步流程继续留在脆弱的人肉记忆上。

### 4. `context-mode` 以“项目可审阅镜像 + 官方安装路径文档化接入”作为第一阶段边界

决策：

- vendored `context-mode` 仓库的职责是提供本地可审阅源码、说明书与必要时的调试参考。
- 项目侧文档应明确其官方可行接入路径至少包括：
  - Claude Code 插件市场安装；
  - MCP-only fallback（如 `claude mcp add context-mode -- npx -y context-mode`）。
- 文档应点明它负责的能力边界：MCP server、PreToolUse / PostToolUse / SessionStart hooks、以及相关 slash commands / ctx commands。

原因：

- `context-mode` 的官方安装模型本来就不是“把仓库复制进来然后直接变成项目源码的一部分”。
- 先把“源码镜像”和“安装路径”讲清楚，比过早写项目私有 fork 更稳。

替代方案：

- 强行把 vendored `context-mode` 当作项目内嵌插件直接运行。
- 不采用，因为这会与其官方安装方式对着干，也会扩大第一阶段实现范围。

### 5. `agent-clip` 以“独立 Pinix Clip 工作流参考”作为第一阶段边界

决策：

- vendored `agent-clip` 仓库作为本地镜像与参考实现保留。
- 项目侧文档要明确：`agent-clip` 仍然是独立的 Pinix Clip 项目，保留它自己的 `make package`、`dist/agent.clip`、`pinix clip install/upgrade` 工作流。
- 第一阶段不把 `agent-clip` 的命令、进程模型或 UI 嵌入当前 `kimi-cli` 核心运行时。

原因：

- 这样可以避免把两个独立系统硬塞进一个进程模型里。
- 先把它作为邻接能力和源码资产引进来，比直接混血安全得多。

替代方案：

- 直接把 `agent-clip` 的构建、命令或 UI 接进当前主仓库默认运行路径。
- 不采用，因为这会在没有充分验证边界前制造过大的耦合面。

### 6. 验证标准优先检查“路径、刷新、文档边界”三件事

决策：

- 实现完成后，优先验证：
  - 两个上游镜像是否位于正确路径；
  - opensrc 刷新流程是否能发现它们；
  - 开发者是否能从文档中看懂 `opensrc` 镜像与项目接线的边界。

原因：

- 第一阶段的价值在于把治理边界立住，而不是一上来就把所有运行细节编成宇宙真理。

替代方案：

- 一开始就要求完整的本地 wrapper、自动构建与深度运行时耦合。
- 不采用，因为这会让 change 体积失控，也会遮蔽本次最核心的治理目标。

## Risks / Trade-offs

- [Vendored 仓库会增加体积与更新噪音] → 通过递归刷新脚本和清晰边界控制维护成本。
- [开发者可能把 vendored 源码误认成主项目活跃依赖] → 文档必须明确区分“本地镜像”“安装路径”“项目接线”。
- [`context-mode` 官方安装依赖插件市场或 MCP 注册] → 文档同时保留 marketplace 与 MCP-only fallback 两条路径。
- [`agent-clip` 依赖 Pinix Clip 打包环境] → 第一阶段只要求把工作流边界讲清楚，不要求进入主仓库默认 CI。
- [旧脚本可能继续漏掉嵌套仓库] → 通过递归发现与 smoke check 让问题显性化。

## Migration Plan

1. 在 `opensrc/repos/github.com/` 下加入 `epiral/agent-clip` 与 `mksglu/context-mode` 上游镜像。
2. 修正 opensrc 刷新脚本与相关说明，使其从正确根目录递归发现 vendored git 仓库。
3. 在 `opensrc/` 之外补齐项目侧文档 / 包装入口，说明 `context-mode` 与 `agent-clip` 的接入边界。
4. 运行 smoke check，确认路径、刷新流程与文档边界都成立。

回滚策略：

- 如果接入后发现维护成本不值得，可移除新增的 vendored 目录与对应文档；
- 刷新脚本的路径修正应当保留，因为它同时修复了当前已有 opensrc 布局的问题。

## Open Questions

- 无阻塞问题。第一阶段默认目标是“vendoring + 刷新 + 文档边界”；如果后续需要项目本地 wrapper 或更深的运行时接线，可以作为后续独立 change 继续推进。
