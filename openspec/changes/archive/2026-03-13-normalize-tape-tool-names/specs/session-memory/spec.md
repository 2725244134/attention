## MODIFIED Requirements

### Requirement: Handoff SHALL append a caller-provided anchor state
系统 SHALL 提供 Bub/Republic-compatible 的 `handoff` 能力。handoff MUST 通过向 tape 追加新的 `anchor` 完成基线切换，而不是重写或截断历史。调用方 MAY 提供 `summary` 等状态字段，这些字段会被写入新的 anchor `state`。CLI/slash 路径继续使用 `/handoff`；对应的 agent tool MUST 使用 provider-safe 的 `tape_handoff` 名称，而不是 dotted function name。系统暂不要求实现 internal command。

#### Scenario: User invokes handoff
- **WHEN** 用户执行 `/handoff`
- **THEN** 系统会向当前 tape 追加新的 `anchor`
- **THEN** 用户提供的名称与状态会被写入该 anchor

#### Scenario: Handoff without caller-provided summary
- **WHEN** 调用方没有直接提供 summary
- **THEN** 系统仍然会创建新的 anchor
- **THEN** handoff service 不会因为缺少 summary 而自行生成新的总结文本

### Requirement: Reset SHALL be a tape-native operation
系统 SHALL 提供 `/reset`、`tape_reset` 与对应 tape-native reset 操作来重置当前活动 tape。重置后系统 MUST 重新建立新的 bootstrap anchor，使会话可以继续运行。

#### Scenario: Reset current tape
- **WHEN** 用户执行 `/reset`
- **THEN** 系统会重置当前活动 tape
- **THEN** 旧的活动上下文不会继续作为当前 prompt 来源
- **THEN** 系统会立即创建新的 bootstrap anchor

#### Scenario: Agent invokes tape reset
- **WHEN** agent 调用 `tape_reset`
- **THEN** 系统会重置当前活动 tape
- **THEN** 系统会立即创建新的 bootstrap anchor
- **THEN** 该能力不依赖 checkpoint 或历史回滚语义

#### Scenario: Reset with archive
- **WHEN** 用户执行带归档选项的 `/reset`
- **THEN** 系统会先归档当前 tape 的既有条目
- **THEN** 再重置活动 tape 并创建新的 bootstrap anchor

### Requirement: Users SHALL be able to inspect and query the active tape
系统 SHALL 提供 tape-native 的观测与查询命令，至少包括 `/tape:info`、`/tape:anchors`、`/tape:search` 以及对应的 provider-safe agent tools：`tape_info`、`tape_search`、`tape_handoff`、`tape_reset`。file-backed tape search 的默认匹配策略 SHOULD 对齐 Bub：优先子串匹配，必要时回退到基于 `rapidfuzz` 的模糊匹配。agent tool 的默认显示契约 SHOULD 对齐 Bub；CLI slash MAY 在保持同一字段语义的前提下做更适合终端阅读的展示特化。

#### Scenario: Inspect tape state
- **WHEN** 用户执行 `/tape:info`
- **THEN** 系统返回当前 tape 名称、条目数、anchor 数、最近 anchor 名称和最近 anchor 之后的条目数
- **THEN** 默认输出可以采用 CLI 友好的列表形态
- **THEN** 但字段语义必须与 Bub 的 `tape.info` 保持同构，例如 `name`、`entries`、`anchors`、`last_anchor`、`entries_since_last_anchor`、`last_token_usage`

#### Scenario: List anchors
- **WHEN** 用户执行 `/tape:anchors`
- **THEN** 系统返回当前 tape 中可见的 anchor 列表
- **THEN** 默认输出以 anchor 名称列表为主，而不是默认展开额外的 Kimi 私有字段

#### Scenario: Search current tape
- **WHEN** 用户执行 `/tape:search` 并提供查询文本
- **THEN** 系统会基于当前活动 tape 的真实条目返回匹配结果
- **THEN** 匹配过程会优先使用子串匹配，并可按 Bub 兼容策略使用模糊匹配补足召回
- **THEN** 默认结果表示应与 Bub 的 `tape.search` 保持同构的结构化列表语义，优先返回带 `date` 与 `data` 的条目表示，而不是 CLI 私有摘要行

#### Scenario: Agent inspects tape state through tools
- **WHEN** agent 调用 `tape_info` 或 `tape_search`
- **THEN** 系统会基于该次 tool 调用所属的当前活动 tape 返回结果
- **THEN** 工具实现不会退回到静态 session 文件路径推断
- **THEN** `tape_info` 与 `tape_search` 的默认文本格式应保持 Bub-compatible 契约
- **THEN** slash 路径可以复用同一字段语义，但不要求逐字共享同一文本形态
