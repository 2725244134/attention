# Telegram Workspace + Docker 部署模板

这个示例采用 Bub 风格的最小部署路径：

```text
Docker entrypoint
  -> /workspace/startup.sh
  -> /workspace/telegram/poll_telegram.py
  -> kimi --print --quiet -S ... -c ...
  -> Agent 自己调用 telegram skill 出站
```

这里没有内建 IM framework。Telegram 入站轮询、offset 管理和调度逻辑都放在工作区脚本里，`kimi-cli` 只负责单次运行。

## 目录结构

```text
deployments/telegram-runtime/
├── .env.example
├── compose.yaml
├── data/
│   └── config.toml.example
├── Dockerfile
├── entrypoint.sh
└── workspace/
    ├── .agents/
    │   └── skills/
    │       └── telegram/
    │           ├── SKILL.md
    │           └── scripts/
    │               └── telegram_send.py
    ├── agent.yaml
    ├── startup.sh
    └── telegram/
        ├── poll_telegram.py
        └── state.json
```

容器内的固定协议路径是：

- `/workspace/startup.sh`
- `/workspace/telegram/poll_telegram.py`
- `/workspace/.agents/skills/telegram/`
- `/data/config.toml`

## 快速启动

推荐直接使用 Compose，入口和 Bub 一样是：

```bash
docker compose up -d --build
```

在 `deployments/telegram-runtime/` 目录下准备运行环境：

```bash
cd deployments/telegram-runtime
cp .env.example .env
mkdir -p data
cp data/config.toml.example data/config.toml
```

然后编辑：

- `.env`，填入 `KIMI_TELEGRAM_TOKEN`
- `data/config.toml`，填入你的模型 provider 配置

启动和查看日志：

```bash
docker compose up -d --build
docker compose logs -f app
```

停止：

```bash
docker compose down
```

## 低层调试方式

如果你想跳过 Compose，仍然可以直接构建并运行：

```bash
docker build -f deployments/telegram-runtime/Dockerfile -t kimi-telegram-runtime .
```

```bash
docker run --rm -it \
  -e KIMI_SHARE_DIR=/data \
  -e KIMI_TELEGRAM_TOKEN=123456:token \
  -v "$(pwd)/deployments/telegram-runtime/workspace:/workspace" \
  -v "$(pwd)/deployments/telegram-runtime/data:/data" \
  kimi-telegram-runtime
```

## Provider 配置

这个部署模板默认通过 `/data/config.toml` 加载配置。`config.toml.example` 给的是最小 `openai_legacy` 模板，你可以替换成自己的 provider、模型名和 `base_url`。

## 工作方式

1. Compose 启动 `app` 容器
2. `entrypoint.sh` 读取 `/workspace/startup.sh`
3. `startup.sh` 周期性调用 `/workspace/telegram/poll_telegram.py`
4. `poll_telegram.py` 拉取 Telegram Bot API 更新并维护 `state.json`
5. 每条文本消息会映射成：

```text
session_id = telegram--<chat_id>
```

6. 脚本调用：

```bash
kimi --print --quiet --agent-file /workspace/agent.yaml -S telegram--<chat_id> -c "<wrapped prompt>"
```

7. Agent 如果决定回复 Telegram，应主动调用内建 `telegram` skill

## 当前示例的边界

- 默认只处理文本消息和带 caption 的消息
- 轮询、offset、过滤策略都在 `/workspace/telegram/`，你可以继续让 Agent 自己修改它
- Telegram 出站 skill 跟着 workspace 走，放在 `/workspace/.agents/skills/telegram/`
- 模板内置了一个最小 `agent.yaml`，默认排除了 `TapeInfo`、`TapeHandoff`、`TapeReset`，以兼容部分只支持较窄 tool schema 的 OpenAI 兼容网关
- 它不会自动把 CLI 输出发回 Telegram；真正的 Telegram 回复必须走 `telegram` skill
- Compose 只是部署入口，不改变这套 workspace 协议

## 可选依赖

如果你的工作区脚本还需要额外 Python 依赖，可以在 `/workspace/kimi-reqs.txt` 里声明，容器启动时会自动安装。
