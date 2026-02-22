# AGENTS.md

此文件为 AI Coding Agent 在本工作区工作时提供指导。

## 路径索引

### 原始文档

- `Attention.md`（原始项目 AGENTS 文档）

### 主开发仓

- 根目录 `.` 就是主开发仓（fork）
- `origin`: `https://github.com/2725244134/attention.git`
- `upstream`: `https://github.com/MoonshotAI/kimi-cli`

### 参考仓

- `references/bub`
- `references/republic`
- `references/kimi-cli`

说明：
- 参考仓默认仅用于阅读和借鉴。
- 参考仓 `origin push` 已禁用（`DISABLED`），避免误推。
- 批量更新参考仓使用 `scripts/pull-references.sh`。

## 当前布局

```text
.
├── AGENTS.md
├── Attention.md
├── orchestrator/
│   ├── ALWAYS/
│   └── PROGRAMS/
├── references/
│   ├── bub/
│   ├── republic/
│   └── kimi-cli/
└── scripts/
```

## Boot Sequence

1. 用户指定 Program（如 `继续 P-2026-001`）
2. 读取 `orchestrator/ALWAYS/BOOT.md`
3. 按加载顺序读取相关文件
4. 输出 Program 状态和下一步

如果用户未指定 Program，扫描 `orchestrator/PROGRAMS/` 展示任务列表。

## 路径约定

- 主开发仓：根目录 `.`
- 参考仓：`references/*`
- Program 文档根：`orchestrator/PROGRAMS/`
- 资源映射：`orchestrator/ALWAYS/RESOURCE-MAP.yml`

## 提交前检查

- `program-docs-updated` hook 通过 `scripts/check-program-docs.sh` 执行。
- 脚本检查 `orchestrator/PROGRAMS` 下 Program 文档时间戳。
