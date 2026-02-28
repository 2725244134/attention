# Session Context

## User Prompts

### Prompt 1

1. High：same-session serial 被破坏，当前实现会并发发起同一
     session 的多个 prompt，且结果可能互相污染。关键点在
     _running_task 在真正 await handler 前就被置空（src/kimi_cli/
     channels/telegram/inbox.py:83），后续消息会再次创建新任务（src/
     kimi_cli/channels/telegram/inbox.py:141），而 handler 注册为并
     发处理（block=False，见 src/kimi_cli/channels/telegram/
     channel.py:90）。同时 runner 把事件文本追加到“所有 pending
     prompt”缓冲（src/kimi_cli/channels/runner/process.py:268），会
     导致串流内容串线。我做了最小复现，max_active=2。
  2. High：session_key 直接作为 Session 目录名使...

### Prompt 2

config_file = PosixPath('/home/cctop/.kimi/confi… │ │
│ │            config_text = 'default_model =                    │ │
│ │                          "custom-claude-sonnet"\ndefault_th… │ │
│ │                          = false\n\n[models]\n\n[mode'+590   │ │
│ │    default_config_file = PosixPath('/home/cctop/.kimi/confi… │ │
│ │ is_default_config_file = True                                │ │
│ ╰──────────────────────────────────────────────────────────────╯ │
╰────────────────────────────...

### Prompt 3

config应该设置telegram =true才对

### Prompt 4

[Request interrupted by user]

### Prompt 5

我的意思是在channel下面配置哪一个enable，先看到是否enabel再读channel.telegram

### Prompt 6

[Request interrupted by user]

### Prompt 7

不要用集合，直接通过 telegram = true

