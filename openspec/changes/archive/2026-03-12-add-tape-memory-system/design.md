## Context

当前 Kimi Code CLI 的会话主路径仍然建立在线性 `context.jsonl`、checkpoint、`/compact`、`/clear` 这些线性 history 操作之上。这套模型天然偏向“重写一段历史”，而不是“维护一条 append-only tape”，因此和 Republic/Bub 的 tape 模型并不一致。

当前方向已经明确：

- 不做 backward compatibility
- 不在现有 `Context` 之上叠 memory layer
- 不引入 Bub hook framework
- 直接把会话上下文切换为 tape-backed 模型

对照参考实现后，本次分层需要按 `Republic : Bub` 的方式重新收敛：

- `kosong` 对齐 Republic，负责底层原语：
  - `TapeEntry`
  - `TapeStore` protocol
  - `InMemoryTapeStore`
  - `TapeQuery`
  - `TapeContext`
  - `TapeManager`
- `kimi-cli` 对齐 Bub，负责高层业务：
  - `FileTapeStore`
  - `TapeService`
  - session -> tape 映射
  - slash commands / runtime integration
  - `KimiSoul` / Agent runtime 集成

这意味着当前 design 中“由 `KimiSoul` 自己散落记录 turn”、“由 `kosong` 提供 file-backed store”、“anchor state 固定为累计摘要”等假设都需要收回，改为尽量贴近 Republic/Bub 的现成分层与语义。

参考实现位置：

- Republic:
  - `opensrc/repos/github.com/bubbuild/republic/src/republic/tape/entries.py`
  - `opensrc/repos/github.com/bubbuild/republic/src/republic/tape/store.py`
  - `opensrc/repos/github.com/bubbuild/republic/src/republic/tape/query.py`
  - `opensrc/repos/github.com/bubbuild/republic/src/republic/tape/context.py`
  - `opensrc/repos/github.com/bubbuild/republic/src/republic/tape/manager.py`
- Bub:
  - `opensrc/repos/github.com/bubbuild/bub/src/bub/builtin/context.py`
  - `opensrc/repos/github.com/bubbuild/bub/src/bub/builtin/store.py`
  - `opensrc/repos/github.com/bubbuild/bub/src/bub/builtin/tape.py`
  - `opensrc/repos/github.com/bubbuild/bub/src/bub/builtin/tools.py`

## Goals / Non-Goals

**Goals:**

- 把 tape 的核心原语下沉到 `kosong`，并与 Republic 的 `entries/query/context/manager/store` 分层对齐。
- 把 file-backed store、session 映射、tape service 和用户可见命令放在 `kimi-cli`，并与 Bub 的应用层职责对齐。
- 让 tape 成为 session 上下文的唯一持久化来源。
- 让默认 session 生命周期也尽量向 Bub 靠拢：稳定来源身份决定 session id，session id 再决定 tape；默认启动不再等同于“创建全新 UUID session”。
- 用共享的 `TapeManager.record_chat()` 记录一次完整交互，而不是在 `KimiSoul` 生命周期里散落写 entry。
- 用共享的 `TapeContext.select` 负责 tape -> prompt `Message[]` 的映射，并默认复制 Bub 的选择逻辑。
- 让 `kosong` 提供 tape-aware runtime 入口，使主运行时可以直接传入 `tape/context`，而不是在应用层先手工构造 `Message[]`。
- 用 `/handoff`、`/reset`、`/tape:*` 取代旧的 `/compact`、`/clear` 心智模型；`/compact` 直接删除，不保留手动命令或自动 fallback。当前 change 会注册 Bub-compatible `tape.handoff`、`tape.info`、`tape.search`、`tape.reset` agent tools，但先不处理 Bub 的 cmd 形态。
- 让 `tape.*` tools 的输出契约对齐 Bub；CLI `/tape:*` slash 默认复用同一批字段与数据语义，但允许针对终端交互做轻量展示特化，而不是被强制锁死为 Bub 的原始文本形态。

**Non-Goals:**

- 本次不引入 Bub hook framework，也不把整个 runtime 改造成 Bub。
- 本次不要求立刻删除现有 `step(history: Sequence[Message])` 低阶入口，但它不再是 `kimi-cli` 主路径的长期 integration seam。
- 本次不实现 Bub 风格 internal command 暴露。
- 本次不保留 `/compact` 兼容命令、隐藏 shim 或自动 compaction fallback。
- 本次不实现 `ForkTapeStore`、`merge_back`、subagent `inherit/temp/custom session` 隔离策略；这些属于独立的 `add-tape-fork-isolation` change。
- 本次不保证旧 `context.jsonl`、旧 session 或旧 checkpoint 语义可继续使用。
- 本次不实现跨 session 的全局记忆、向量检索或外部数据库。

## Decisions

### 1. `kosong` 采用 `tape/` 包结构，而不是单文件

决策：

- 在 `packages/kosong/src/kosong/contrib/context/tape/` 中引入包结构，而不是单个 `tape.py`。
- 拟拆分为：
  - `entries.py`
  - `store.py`
  - `query.py`
  - `context.py`
  - `manager.py`
  - `__init__.py`

原因：

- 这是 Republic 的自然结构，内容量也已经超过单文件适配范围。
- `TapeContext`、`TapeManager`、`TapeStore` 和 entry/query 是不同职责，拆开更清楚。

### 2. `kosong` 拥有底层 tape 原语，且必须包含 `TapeManager.record_chat()`

决策：

- `kosong` 中的 tape 抽象至少覆盖：
  - `TapeEntry`
  - `TapeStore` protocol
  - `InMemoryTapeStore`
  - `TapeQuery`
  - `TapeContext`
  - `TapeManager`
- `TapeManager.record_chat()` 作为共享编排接口放在 `kosong`，用于以固定顺序记录一次完整交互。
- `KimiSoul` 不再自己散落追加 `message` / `tool_result` / `event` entry，而是调用 `TapeManager.record_chat()`。

原因：

- 这正是 Republic 的分层方式。
- “记录一次交互”的编排职责不应该散落在 `kimi-cli` 业务层，否则 `kosong` 只剩存储协议，抽象层级过低。

约束：

- `record_chat()` 需要支持 run 级别的 `run_id` 关联。
- 第一阶段即独立记录 `tool_call` 与 `tool_result`，而不是继续把它们折叠成单纯 `message`。

### 3. `TapeContext.select` 放在 `kosong`，默认复制 Bub 的 prompt 映射规则

决策：

- `TapeContext.select` 定义在 `kosong` 的 `context.py` 中。
- `kosong` 提供默认 selector，语义对齐 Bub 的 `_select_messages()`：
  - `message` -> 直接变成 prompt message
  - `tool_call` -> 变成 `{"role": "assistant", "tool_calls": ...}`
  - `tool_result` -> 变成 `{"role": "tool", ...}`
  - `anchor` / `event` / `error` 默认不进入 prompt messages
- `kimi-cli` 直接复用该默认 selector，而不是再维护一份私有映射逻辑。

原因：

- tape -> prompt 是上下文抽象的核心，不应该留在应用层兜底。
- Bub 已经证明 `tool_call` / `tool_result` 独立 entry + selector 重建 prompt 是可行且清晰的。

### 4. `kosong` 需要新增 tape-aware runtime 入口，`kimi-cli` 主路径优先迁移到该入口

决策：

- `kosong` 新增 tape-aware runtime 入口，允许调用方直接传入 `tape` / `TapeContext` / `TapeManager` 相关句柄，而不是先在应用层自行读取和拼装 `Message[]`。
- `kimi-cli` 的主运行时改走这个新入口，使 `tape -> selected entries -> prompt payload -> model call -> record_chat` 这一整条链路尽可能在 `kosong` 内闭合。
- 现有 `step(history: Sequence[Message])` 保留为低阶入口，供现有 provider tests、简单脚本和兼容路径继续使用；但它不再是主 runtime 的核心边界。

原因：

- Bub 调 Republic 的方式是把 `tape` 句柄交给下层，再由下层根据 `tape + context` 准备 messages payload；不是在应用层先算好 `Message[]` 再调用底层。
- 如果继续让 `kimi-cli` 在应用层自己拼 `Message[]`，那么我们虽然在数据模型上对齐了 Republic/Bub，但运行时边界仍然是旧的。
- 分层上，`TapeContext.select`、`record_chat()`、请求准备逻辑本来就应该靠近同一层；否则 tape-aware runtime 仍会在应用层被重新拆散。

约束：

- 新入口应该优先复用现有 provider / tooling / `generate()` 能力，而不是一次性重写所有底层实现。
- 需要允许 `tape` 主路径与旧 `Message[]` 主路径并存一段时间，避免一次性打爆现有 provider tests。

### 5. `kimi-cli` 对齐 Bub，拥有 `FileTapeStore`、`TapeService` 和 session 映射

决策：

- `file-backed` 实现不再放进 `kosong`，而是放进 `kimi-cli`。
- `kimi-cli` 新增 Bub 风格的 app 层组件：
  - `FileTapeStore`
  - `TapeService`
  - session -> tape 名称 / 路径映射
  - slash command 封装
  - Bub-compatible `tape.*` tool 封装
- tape 持久化落在全局 tape store 目录中，每条 tape 对应一个 `<tape_name>.jsonl` 文件。
- `tape_name` 的生成策略对齐 Bub，由 workspace 和 session id 映射得到，而不是在 session 目录里固定放一个 `tape.jsonl`。

原因：

- 这是 Bub 的职责边界：Republic 提供 store protocol 和 in-memory 实现，应用层自己实现 file-backed store。
- `FileTapeStore` 带有明显的产品与部署语义，例如文件路径、归档命名、模糊搜索和 tape 命名策略；这些都更接近 `kimi-cli`。

### 5.1 默认 session 生命周期向 Bub 靠拢：稳定身份优先，显式新建次之

决策：

- `kimi-cli` 的默认启动路径不再以“每次进程启动都生成新的 UUID session”为主。
- 默认 session id 应由调用来源稳定解析，优先采用 Bub 风格的来源身份，例如 `channel:chat_id`；对于本地 shell/print/wire/acp 等单端入口，应提供稳定的默认来源身份，而不是每次启动都生成随机 id。
- `workspace + session_id -> tape_name` 的映射规则保持不变；变化的是“默认如何得到 session_id”。
- 显式创建新会话必须成为单独入口，例如新的 `--new-session` 或等价 UI 行为；只有显式新建时，系统才生成新的 UUID session id 与新的 tape。
- `--session` 仍然保留为显式绑定某个 session id 的入口。
- `--continue` / `last_session_id` 可以保留为兼容性的会话切换辅助，但不再是默认主路径，也不应继续主导 tape 选择语义。

原因：

- Bub 的 tape 层只负责 `session_id + workspace -> tape`，默认是否复用还是新建由更上层来源身份决定；它不会像当前 Kimi 一样把“启动新进程”默认解释成“新 session”。
- 如果默认总是生成新的 UUID session，虽然底层已经是 tape-native，但产品层心智仍然偏离 Bub，也会让会话持续性依赖 `--continue` 和额外 metadata，而不是来源稳定身份。
- 把默认 session 生命周期改成“稳定身份优先”，可以让 shell、wire、channel 与 future web/UI 行为共享同一条 Bub 风格主路径。

约束：

- 本次只要求默认主路径改成稳定 session identity，不要求完全删除 `Session` dataclass、wire log 或本地 metadata。
- 当前 `Session.create()` 的“若 tape 已存在则 truncate”语义不能再用于默认启动路径；默认路径应改成 open-or-create，而不是 destructive create。
- 如果某个入口天然就是一次性任务，它也应通过显式“新 session”语义表达，而不是偷偷复用“默认启动就新建”的旧行为。

### 6. 默认上下文选择是“latest anchor boundary + tail”，不是“固定累计摘要 schema”

决策：

- 默认 `TapeContext(anchor=LAST_ANCHOR, select=...)` 只把最新 anchor 之后的条目送入 selector。
- anchor 的 `state` 保持为泛型 `dict[str, Any]`，不在底层抽象中固定 schema。
- `summary` 只是高层 handoff 调用方可选写入的一个键，不是 tape abstraction 的强制字段。

原因：

- 这是 Republic/Bub 的实际行为：anchor 是边界与元数据，不是底层强约束的“累计摘要对象”。
- 保持泛型 state 后，bootstrap anchor 也可以像 Bub 一样写入 `owner`、`archived` 等非 summary 信息。

影响：

- 设计文本不再宣称“anchor state 必须是累计摘要状态”。
- 若上层希望保存 `summary`，由 handoff 调用方在 state 中显式写入。

### 7. `handoff` 对齐 Bub/Republic：调用方提供 summary/state，服务只负责落 anchor

决策：

- `handoff` service 语义对齐 Republic/Bub：调用方提供 `name` 与可选 `state`，服务负责把它们追加成新的 `anchor` / `handoff event`。
- 如果调用方希望把 summary 落入 anchor `state`，由调用方显式提供，例如写入 `state["summary"]`。
- 当前 change 通过 `kimi-cli` 现有 CLI/slash 路径以及 Bub-compatible `tape.handoff` agent tool 暴露 handoff，但先不实现 Bub 风格 internal cmd。

原因：

- Republic 的 `handoff()` 与 Bub 的 `TapeService.handoff()` 本身都不负责生成 summary，而是把调用方给定的 `state` 落盘。
- 因此本次对齐的重点是保持 handoff 的 primitive/service 责任边界，而不是在 spec 里追加一个参考实现里没有的内建总结步骤。

### 8. 搜索策略直接复制 Bub 的 file-backed 实现

决策：

- `kimi-cli` 的 `FileTapeStore` 查询行为直接对齐 Bub：
  - 先做大小写无关的子串匹配
  - 再做基于 `rapidfuzz.fuzz.WRatio` 的模糊匹配
  - 维持 Bub 的最小长度、阈值和候选数约束
- `/tape:search` 与 `tape.search` 复用同一套查询实现。

原因：

- 这是已有参考实现，不需要在第一阶段重新发明一套搜索策略。
- 直接复制 Bub 行为，能让 spec、debug 和后续实现有统一基线。

### 8.1 `tape.*` tool 对齐 Bub，CLI `/tape:*` 允许轻量展示特化

决策：

- `tape.info` 默认输出应复用 Bub 的 key-value 文本格式，例如 `name:`、`entries:`、`anchors:`、`last_anchor:`。
- `/tape:info` 默认输出应保留与 Bub 同构的字段集合，但允许按 CLI 终端阅读习惯渲染成列表形式。
- `/tape:search` 与 `tape.search` 默认输出应复用 Bub 的结构化结果形态，优先返回带 `date` 与 `data` 的列表表示，而不是 CLI 私有的 `#id [kind] payload` 摘要行。
- `/tape:anchors` 默认应复用 Bub 的简单列表语义，优先返回 anchor 名称列表；如需展示 state，应作为明确的扩展模式，而不是默认显示契约。

原因：

- 仅让底层语义对齐 Bub 还不够；tool surface 仍需要稳定贴住 Bub，避免 agent 侧比较基线漂移。
- CLI slash 是面向终端用户的交互层，可以在不改字段语义的前提下做轻量展示特化，避免可读性被 Bub 的原始文本形态绑死。
- 对齐展示契约后，CLI、agent tool、debug 文档与参考实现可以共享更稳定的比较基线。

约束：

- 本次只要求 agent tool 默认显示契约对齐 Bub，不要求照搬 Bub 的 internal cmd 入口。
- slash 特化不应引入额外字段、隐藏字段或私有缩略语；它只能改变呈现形态，不能改变语义字段集合。
- 如果 Kimi 需要额外的调试信息，应通过显式扩展参数或独立调试入口提供，而不是覆盖默认输出。

### 9. Fork / merge_back 隔离明确留给后续 change

决策：

- 本 change 不实现 `ForkTapeStore`、`contextvars` scope 隔离或 subagent merge-back 策略。
- 当前 design 中与 subagent / temp session 相关的 tape fork 需求，全部转交 `add-tape-fork-isolation` change。
- 本 change 只保证主会话与 debug / replay 主路径切到 tape-native 抽象；不在这一轮解决临时 fork 隔离。

原因：

- fork 机制本身就是一个独立的抽象层，范围足够大，已经被拆成单独 change。
- 如果在本 change 里半做半不做，会模糊 main tape 与 fork tape 的边界。

### 10. `Context` 保留为薄适配 seam，但其下游改为 tape-aware runtime 入口

决策：

- `src/kimi_cli/soul/context.py` 仍保留 `Context` 这个替换边界，以降低 callsite churn。
- 但 `Context` 内部只负责连接 `TapeService` / `TapeManager` / `TapeContext`，不再承载 checkpoint / revert 语义。
- `KimiSoul` 不再把 `Context.history` 当作最终的模型调用输入，而是把 `tape/context` 交给 `kosong` 的 tape-aware runtime 入口。

原因：

- 这是当前阶段改动面最小的替换方式。
- 我们需要的是把上下文来源和请求准备边界一起迁到正确位置，而不是只换掉存储格式却保留旧 runtime 结构。

### 11. `/compact` 不保留为 tape 时代的命令或 fallback

决策：

- `handoff + anchor boundary` 是唯一的上下文边界切换模型。
- 旧的 `/compact` 命令直接删除，不保留 compatibility shim。
- 旧的自动 compaction fallback 也直接删除；运行时不再在上下文过长时隐式重写历史。

原因：

- Bub 没有独立的 `/compact` 用户命令，收敛到 `handoff` 才能保持一致的心智模型。
- 如果同时保留 `handoff` 和 `/compact`，用户会面对两套“缩短上下文”的入口，边界会继续模糊。
- 隐式 fallback 会把“何时重写历史”的决定偷偷塞回 runtime，破坏 tape-native 的显式边界管理。

影响：

- 用户和上层调用方需要通过 `handoff` 主动建立新的 anchor，而不是依赖自动压缩。
- 上下文过长时，系统应暴露真实问题，而不是悄悄触发旧 compaction 逻辑。

## Risks / Trade-offs

- [分层漂移] 如果又把 `record_chat()` 或 selector 逻辑留在 `kimi-cli`，会重新退回“底层只有 store，应用层散落语义”的状态。通过把两者都收进 `kosong` 来规避。
- [双入口并存] 在迁移期内，`tape-aware runtime` 与 `step(history)` 两条入口会短暂并存，需要明确哪些路径已经迁移、哪些仍是兼容用途。
- [handoff 作者责任] 如果产品希望保存 summary，就必须明确由哪个调用方来生成并传入 handoff；这一责任不能被模糊地塞进 handoff service。
- [file-backed store 留在 app 层] 这会让 `kimi-cli` 新增一层 tape service 代码，但换来的是与 Bub 一致、职责更清晰的分层。
- [fork 暂缓] 在 `add-tape-fork-isolation` 落地前，subagent / temp session 的 tape 隔离仍然是已知缺口，因此本 change 不应承诺相关行为。
- [tool 上下文通道] Bub-compatible `tape.*` tools 需要拿到当前活动 tape 的运行时上下文；如果仍然只注入静态 `Session`，在 subagent / 临时 tape 路径上会打错目标。
- [显示契约漂移] 如果 `tape.*` tools 偏离 Bub 的默认输出，agent、测试和参考实现之间的比较基线会漂移；slash 特化也必须受“字段集合不变”的约束。
- [显式边界管理] 删除 `/compact` 后，运行时不再提供隐藏的自动压缩兜底；需要调用方或用户通过 `handoff` 主动管理 anchor 边界。
- [no backward 是真实破坏性变更] 旧 session、旧 `context.jsonl`、旧 `/compact` `/clear` 语义都会被淘汰。

## Migration Plan

1. 在 `packages/kosong/src/kosong/contrib/context/tape/` 中实现 Republic 风格的 tape primitives、默认 Bub-compatible selector，以及 `TapeManager.record_chat()`。
2. 在 `packages/kosong/` 中新增 tape-aware runtime 入口，让调用方可以直接传入 `tape/context` 发起一次 step，并在内部完成上下文选择与请求准备。
3. 在 `src/kimi_cli/` 中新增 Bub 风格的 `FileTapeStore` / `TapeService`，并把 tape 持久化切到全局 `tapes/` store 与 Bub 风格的 session->tape 映射。
4. 把 `src/kimi_cli/soul/context.py` 改成基于 `TapeService` + `TapeContext` 的薄适配层，删除 checkpoint / revert / D-Mail 相关语义。
5. 在 `KimiSoul` / Agent runtime 中改为调用 `kosong` 的 tape-aware runtime 入口与共享的 `TapeManager.record_chat()`，并接入现有 CLI/slash 路径的 tape-native commands。
6. 为 `handoff/info/search/reset` 接入 Bub-compatible `tape.*` agent tools，并为它们提供当前活动 tape 的运行时上下文通道。
7. 对齐 `tape.*` tool 的默认显示契约与 Bub，并让 `/tape:*` slash 在共享同一字段语义的前提下使用适合 CLI 的展示形式。
8. 删除 `/compact` 命令与自动 compaction fallback，把上下文边界管理统一收敛到 `handoff + anchor`。
9. 同步改造 debug / replay / shell 路径，让它们读取同一套 tape-native 上下文基线。
10. 更新测试与文档，明确 fork 隔离属于后续 `add-tape-fork-isolation`，本 change 不覆盖。

## Resolved Details

- 包结构：采用 `tape/` 包，不采用单文件。
- runtime 入口：新增 tape-aware 主路径，旧 `step(history)` 暂保留为低阶兼容入口。
- 存储布局：对齐 Bub，使用全局 `tapes/` store 与 session->tape 映射，而不是 session-local `tape.jsonl`。
- tool entries：第一阶段即独立落 `tool_call` / `tool_result`。
- tool surface：对齐 Bub 暴露 `tape.handoff`、`tape.info`、`tape.search`、`tape.reset`，但暂不实现 internal cmd。
- query display：默认 `info/search/anchors` 输出也要尽量复用 Bub 的文本/YAML/list 契约，而不是维持 CLI 私有格式。
- compaction 边界：不再保留 `/compact` 或自动 fallback，缩短上下文统一通过 `handoff + anchor`。
- 搜索策略：直接复制 Bub 的 substring + `rapidfuzz` 模糊匹配。
- Web / replay 范围：第一阶段只需要理解 `/reset` 后的 replay 基线变化，不要求额外展示 anchor 内部状态。
