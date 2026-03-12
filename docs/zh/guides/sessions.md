# 会话与上下文

Kimi Code CLI 会自动保存会话状态，方便你在同一工作目录中继续之前的任务。当前版本的会话模型基于 append-only `tape`，而不是旧的线性 `context.jsonl`。运行时恢复上下文时，会从当前会话对应的活动 `tape` 读取最新 anchor 之后的条目，再结合 `wire.jsonl` 做启动回放。

## 会话续接

默认启动 Kimi Code CLI 时，系统会优先复用当前工作目录和当前入口对应的稳定会话，而不是像旧版本那样每次都创建新的 UUID 会话。对于 Shell、Print、Wire 和 ACP 这几条主路径，系统会分别解析稳定的默认 session identity，再映射到对应的活动 `tape`。

**默认复用当前入口的稳定会话**

直接启动即可复用默认会话：

```sh
kimi
```

如果你在 Print 模式或 Wire 模式下启动，系统同样会复用该入口自己的稳定默认会话，而不是偷偷创建新的临时会话。

像 `/init` 这样的 helper run 也会复用同一套 tape runtime，但它们会显式使用 `temp/...` 临时会话，因此不会污染当前活动会话。

**显式新建会话**

如果你希望保留当前会话，同时开始一条全新的 `tape`，使用 `--new-session`：

```sh
kimi --new-session
```

**切换到指定会话**

使用 `--session` 参数可以切换到指定 ID 的会话：

```sh
kimi --session abc123
```

**在运行中切换会话**

输入 `/sessions`（或 `/resume`）可以查看当前工作目录的所有会话列表，使用方向键选择要切换的会话：

```text
/sessions
```

列表会显示每个会话的标题和最后更新时间，帮助你找到想要继续的对话。

**启动回放**

当你重新进入一个已有会话时，Kimi Code CLI 会回放最近的用户轮次，让你快速恢复工作上下文。回放依赖 `wire.jsonl`，而真正的 prompt 上下文恢复来自活动 `tape`。

## Tape、重置与 handoff

当前会话的持久化上下文保存在全局 `tapes/` store 中。每个会话都会映射到一个稳定的 `tape_name`，对应一个独立的 JSONL 文件。这个文件会记录用户消息、Assistant 消息、工具调用结果、anchor 和事件条目。

如果你只是想在当前会话里划出一个新的上下文边界，可以使用 `/handoff`：

```text
/handoff
/handoff release-summary
/handoff release-summary {"summary":"保留当前结论"}
```

`/handoff` 会向当前活动 `tape` 追加一个新的 anchor，不会重写历史。如果你在命令后追加普通文本，系统会把它作为 `summary` 写入 anchor `state`。

如果你想把当前活动 `tape` 重置到一个新的起点，可以使用 `/reset`：

```text
/reset
/reset --archive
```

`/reset` 会清空当前活动 `tape`，然后立即写入新的 bootstrap anchor。使用 `--archive` 时，旧 `tape` 会先被归档到 `tape-archives/`。

## 查询与压缩

你可以直接查询当前活动 `tape`：

```text
/tape:info
/tape:anchors
/tape:search build failure
```

- `/tape:info`：显示当前 `tape` 名称、条目数、anchor 数、最近 anchor 和最近 anchor 之后的条目数。
- `/tape:anchors`：列出当前 `tape` 可见的 anchor。
- `/tape:search`：按 Bub 兼容策略查询当前 `tape`，优先做子串匹配，必要时回退到基于 `rapidfuzz` 的模糊匹配。

随着对话变长，你需要通过 `/handoff` 显式建立新的 anchor 边界，或者使用 `/reset` 启动新的 tape。系统不再提供 `/compact` 命令，也不会自动压缩上下文。

::: tip 提示
底部状态栏会显示当前的上下文使用率（`context: xx%`），帮助你判断何时需要 `/handoff` 或 `/reset`。
:::
