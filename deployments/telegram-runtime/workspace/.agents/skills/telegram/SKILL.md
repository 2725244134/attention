---
name: telegram
description: 通过 Telegram Bot HTTP API 主动发送文本、草稿流式消息、图片、贴纸、reaction 和编辑消息。适用于远程 Telegram 运行时的出站回复。
---

# Telegram 出站 Skill

当当前任务来自 Telegram，且你需要真正把消息发回 Telegram 用户时，不要假设 CLI 输出会自动回到聊天里。请使用本 Skill 里的脚本主动调用 Telegram Bot HTTP API。

## 前提

- Telegram Bot token 应通过环境变量提供：
  - 首选：`KIMI_TELEGRAM_TOKEN`
  - 兼容：`TELEGRAM_BOT_TOKEN`
- 你需要知道目标 `chat_id`
- 如果是回复某条消息，提供 `reply_to_message_id`

## 推荐做法

优先使用本 Skill 目录里的 `scripts/telegram_send.py`。

Skill 目录路径会由运行时注入。请先定位当前 Skill 目录，再拼出脚本绝对路径，例如：

```bash
python <skill-dir>/scripts/telegram_send.py send-text --chat-id 123 --text "hello"
```

## 常见动作

### 发送文本

```bash
python <skill-dir>/scripts/telegram_send.py send-text \
  --chat-id 123 \
  --text "任务已经完成"
```

### 回复指定消息

```bash
python <skill-dir>/scripts/telegram_send.py send-text \
  --chat-id 123 \
  --reply-to-message-id 456 \
  --text "收到，我继续处理"
```

### 发送图片

```bash
python <skill-dir>/scripts/telegram_send.py send-photo \
  --chat-id 123 \
  --photo ./artifacts/result.png \
  --caption "这是结果图"
```

`--photo` 可以是本地文件路径，也可以是 Telegram `file_id` 或公网 URL。

### 发送贴纸

```bash
python <skill-dir>/scripts/telegram_send.py send-sticker \
  --chat-id 123 \
  --sticker CAACAgUAAxkBAA...
```

### 设置 reaction

```bash
python <skill-dir>/scripts/telegram_send.py set-reaction \
  --chat-id 123 \
  --message-id 456 \
  --emoji 👍
```

### 编辑已有消息

```bash
python <skill-dir>/scripts/telegram_send.py edit-text \
  --chat-id 123 \
  --message-id 789 \
  --text "进度更新：已经完成第 2 步"
```

### 流式更新草稿

如果 BotFather 已启用 `Threaded Mode`，并且 bot 配置允许 partial streaming，可以用同一个 `draft_id` 多次调用 `send-message-draft`，让 Telegram 侧渐进显示生成中的内容。

```bash
python <skill-dir>/scripts/telegram_send.py send-message-draft \
  --chat-id 123 \
  --draft-id 1001 \
  --text "正在整理结果"
```

然后用同一个 `draft_id` 继续追加：

```bash
python <skill-dir>/scripts/telegram_send.py send-message-draft \
  --chat-id 123 \
  --draft-id 1001 \
  --text "正在整理结果，并准备给出最终结论"
```

## 行为准则

- 只有在用户确实需要 Telegram 侧可见结果时，才主动发消息
- 如果当前运行上下文已经提供了 `chat_id` / `sender_id`，优先使用这些值
- 当需要流式显示时，优先复用同一个 `draft_id` 连续调用 `send-message-draft`
- 不要把敏感 token 打印到终端或写进文件
- API 返回错误时，先阅读错误信息，再决定是否重试或改用别的动作

## 推荐的流式回复模式

对于需要一段时间处理的任务（如搜索、代码生成、长文回复），推荐以下流程：

1. **立即发 sendMessageDraft**，让用户看到「正在处理」的提示，避免用户以为 bot 没反应
2. **处理过程中持续更新 draft**，逐步追加内容（同一个 `draft_id`）
3. **完成后发 sendMessage**，发送最终完整回复

```bash
# 第一步：立即告知用户正在处理
python <skill-dir>/scripts/telegram_send.py send-message-draft \
  --chat-id 123 --draft-id 2001 --text "⏳ 正在处理..."

# 第二步：处理中更新进度
python <skill-dir>/scripts/telegram_send.py send-message-draft \
  --chat-id 123 --draft-id 2001 --text "⏳ 正在处理...已完成第一步"

# 第三步：发送最终结果
python <skill-dir>/scripts/telegram_send.py send-text \
  --chat-id 123 --text "✅ 处理完成！这是最终结果..."
```

> 注意：`draft_id` 可以是任意整数，同一次对话中保持唯一即可（如用时间戳或递增数字）。
