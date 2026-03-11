# 数据路径

Kimi Code CLI 将所有数据存储在用户主目录下的 `~/.kimi/` 目录中。本页介绍各类数据文件的位置和用途。

::: tip 提示
可以通过设置 `KIMI_SHARE_DIR` 环境变量来自定义共享目录路径。详见 [环境变量](./env-vars.md#kimi-share-dir)。

注意：`KIMI_SHARE_DIR` 仅影响上述运行时数据的存储位置，不影响 [Agent Skills](../customization/skills.md) 的搜索路径。Skills 作为跨工具共享的能力扩展，与运行时数据是不同类型的数据。
:::

## 目录结构

```
~/.kimi/
├── config.toml           # 主配置文件
├── kimi.json             # 元数据
├── mcp.json              # MCP 服务器配置
├── credentials/          # OAuth 凭据
│   └── <provider>.json
├── sessions/             # 会话数据
│   └── <work-dir-hash>/
│       └── <session-id>/
│           └── wire.jsonl
├── tapes/                # 全局 tape store
│   └── <workspace-hash>__<session-hash>.jsonl
├── tape-archives/        # `/reset --archive` 的归档
│   └── <tape-name>.jsonl.<timestamp>.bak
├── user-history/         # 输入历史
│   └── <work-dir-hash>.jsonl
└── logs/                 # 日志
    └── kimi.log
```

## 配置与元数据

### `config.toml`

主配置文件，存储供应商、模型、服务和运行参数。详见 [配置文件](./config-files.md)。

可以通过 `--config-file` 参数指定其他位置的配置文件。

### `kimi.json`

元数据文件，存储 Kimi Code CLI 的运行状态，包括：

- `work_dirs`: 工作目录列表及其最后使用的会话 ID
- `thinking`: 上次会话是否启用 thinking 模式

此文件由 Kimi Code CLI 自动管理，通常不需要手动编辑。

### `mcp.json`

MCP 服务器配置文件，存储通过 `kimi mcp add` 命令添加的 MCP 服务器。详见 [MCP](../customization/mcp.md)。

示例结构：

```json
{
  "mcpServers": {
    "context7": {
      "url": "https://mcp.context7.com/mcp",
      "transport": "http",
      "headers": {
        "CONTEXT7_API_KEY": "ctx7sk-xxx"
      }
    }
  }
}
```

## 凭据

OAuth 凭据存储在 `~/.kimi/credentials/` 目录下。通过 `/login` 登录 Kimi 账号后，OAuth token 会保存在此目录中。

此目录中的文件权限设置为仅当前用户可读写（600），以保护敏感信息。

## 会话数据

当前的会话数据分成两层：

- `sessions/`：按工作目录和会话 ID 组织的会话目录，主要保存 `wire.jsonl`
- `tapes/`：全局 append-only `tape` store，保存真正的 prompt 上下文来源

### `wire.jsonl`

`wire.jsonl` 仍然保存在 `~/.kimi/sessions/<work-dir-hash>/<session-id>/` 下，以 JSONL 格式记录会话中的 Wire 事件。它主要用于：

- 启动回放
- 提取会话标题
- Web 和其他前端重放最近轮次

### `tapes/<workspace-hash>__<session-hash>.jsonl`

活动 `tape` 文件保存在 `~/.kimi/tapes/` 下。文件名由工作目录和会话 ID 映射得到的稳定 `tape_name` 组成。

这是当前版本唯一的持久化 prompt 上下文来源。文件中会记录：

- `message`
- `tool_call`
- `tool_result`
- `anchor`
- `event`

恢复会话时，Kimi Code CLI 会从活动 `tape` 读取上下文，而不是依赖旧的 `context.jsonl`。

### `tape-archives/`

当你执行 `/reset --archive` 时，旧的活动 `tape` 会先复制到 `~/.kimi/tape-archives/`，然后再重置当前 `tape` 并写入新的 bootstrap anchor。

::: warning 注意
当前版本不再把 `context.jsonl` 作为主上下文存储格式，也不保证旧的 checkpoint / revert 语义继续可用。
:::

## 输入历史

用户输入历史存储在 `~/.kimi/user-history/` 目录下。每个工作目录对应一个以路径 MD5 哈希命名的 `.jsonl` 文件。

输入历史用于 Shell 模式下的历史浏览（上下方向键）和搜索（Ctrl-R）。

## 日志

运行日志存储在 `~/.kimi/logs/kimi.log`。默认日志级别为 INFO，使用 `--debug` 参数可启用 TRACE 级别。

日志文件用于排查问题。如需报告 bug，请附上相关日志内容。

## 清理数据

删除共享目录（默认 `~/.kimi/`，或 `KIMI_SHARE_DIR` 指定的路径）可以完全清理 Kimi Code CLI 的所有数据，包括配置、会话和历史。

如只需清理部分数据：

| 需求 | 操作 |
| --- | --- |
| 重置配置 | 删除 `~/.kimi/config.toml` |
| 清理所有会话 | 删除 `~/.kimi/sessions/` 目录 |
| 清理特定工作目录的会话 | 在 Shell 模式下使用 `/sessions` 查看并删除 |
| 清理输入历史 | 删除 `~/.kimi/user-history/` 目录 |
| 清理日志 | 删除 `~/.kimi/logs/` 目录 |
| 清理 MCP 配置 | 删除 `~/.kimi/mcp.json` 或使用 `kimi mcp remove` |
| 清理登录凭据 | 删除 `~/.kimi/credentials/` 目录或使用 `/logout` |
