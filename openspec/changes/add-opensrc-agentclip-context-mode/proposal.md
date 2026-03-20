## Why

当前仓库已经用 `opensrc/` 托管 Bub / Republic 等上游参考实现，但 `agent-clip` 与 `context-mode` 仍然处于“会话里知道、仓库里不知道”的状态：前者缺少可审阅的本地镜像与接入边界，后者虽然已经在当前 Claude Code 环境中被使用，却没有在项目内形成稳定、可复用的 vendoring 与集成约定。

现在需要把这两个外部工具通过 `opensrc` 纳入仓库治理范围，补齐同步、只读边界和项目侧接线文档，使后续实现不必一边引用远端 README，一边像在雾里接电线。

## What Changes

- 新增 `opensrc-vendored-tooling` capability，定义第三方工具仓库如何通过 `opensrc` 纳入当前项目。
- 将 `epiral/agent-clip` 与 `mksglu/context-mode` 作为 vendored upstream 仓库纳入 `opensrc/repos/github.com/<owner>/<repo>/`。
- 更新 opensrc 同步约定与脚本，使其支持当前的 `host/org/repo` 目录层级，并对 vendored 仓库执行确定性的 fast-forward 刷新。
- 明确 vendored upstream 默认保持只读；项目侧适配、包装脚本、文档和配置必须落在 `opensrc/` 之外。
- 补齐项目侧集成说明：
  - `context-mode` 作为 Claude Code / MCP / hook tooling 的接入路径与使用边界；
  - `agent-clip` 作为 Pinix Clip 工作流参考与外部 runtime / packaging 资产的接入边界。
- 为后续实现阶段定义验证目标：仓库路径存在、同步脚本可遍历、文档能说明“源码镜像”和“项目接线”分别在哪里。

## Capabilities

### New Capabilities
- `opensrc-vendored-tooling`: 规范外部工具仓库通过 `opensrc` vendoring、同步、只读治理和项目侧接入文档的行为。

### Modified Capabilities
- None.

## Impact

- `opensrc/repos/`: 新增 `github.com/epiral/agent-clip` 与 `github.com/mksglu/context-mode` vendored upstream 目录。
- `opensrc/settings.json`: 继续作为 vendored tree 的只读边界配置来源。
- `scripts/update-opensrc.sh`: 需要修正路径并支持当前嵌套目录布局的刷新逻辑。
- 项目文档 / 工作流说明：需要说明 `context-mode` 的 Claude Code 集成方式，以及 `agent-clip` 的 Pinix Clip 构建 / 升级边界。
- 后续如果需要项目本地包装脚本或配置入口，应放在 `opensrc/` 之外，避免直接修改 vendored upstream。
