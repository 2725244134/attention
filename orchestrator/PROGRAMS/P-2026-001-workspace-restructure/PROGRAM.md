# P-2026-001: Workspace Restructure

## 目标

将当前工作区结构调整为根目录主仓 + references 参考仓 + orchestrator 元数据管理。

## 背景

此前目录结构混合了多种方案，存在路径索引和脚本配置不一致问题。

## 方案

- 主开发仓固定为根目录 `.`。
- 参考仓统一放入 `references/`，默认只读参考。
- Program/Boot/ResourceMap 统一使用 `orchestrator/` 路径。
- pre-commit 直接挂载 Program 文档检查脚本。

## 涉及文件

- `AGENTS.md`
- `Attention.md`
- `orchestrator/ALWAYS/*`
- `scripts/check-program-docs.sh`
- `scripts/pull-references.sh`
- `.pre-commit-config.yaml`

## 验收标准

- [x] 工作区目录结构与路径索引一致
- [x] Program 文档路径统一到 `orchestrator/PROGRAMS`
- [x] pre-commit 可执行 Program 文档检查
