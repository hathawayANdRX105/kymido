# 工具与上下文编排：设计记录

本文件记录 `goal` / `context` / `session_history` / `help` 四个工具的设计思路与
踩过的坑，供后续改动前先读。实现见 `src/g1_harness_tools/`、`src/g2_harness_runtime/`。

## 一句话总览

- **goal**：声明「这个会话在做什么」——一个长期 target + 一个当前 focus，不断切换。
- **context**：压缩期的写入面（write / drop / show / commit），只有内部压缩会话能调。
- **session_history**：压缩后的读取面（summary / list / query / read），压缩后解锁。
- **help**：常驻的用法查询（list / query），不走门控，任何时刻都能问。

读写分面、按状态解锁，是这套工具的骨架：写只在压缩会话里出现，读只在压缩之后出现，
goal 与 help 常驻。

## goal：两层任务状态，模拟节点工作流

设计意图是**用声明出来的状态模拟节点工作流**（LangGraph 的节点/边），但不在运行时
引入图引擎：target 是整条工作流的目标，focus 是一个节点，focus 切换就是边，
切换记录（switch）落库后成为压缩时段的边界锚点。

- 命令按层分组，避免「名词当动作」的伪命令：
  - target 层：`set` / `update` / `cancel` / `done` / `show`
  - focus 层：`focus_next`（切换）/ `focus_extend`（一次性延长预算）
- **focus 是线性的，没有 id**：同时只有一个 active focus；`focus_next` 把旧的封为
  superseded 再开新的，没有回切、没有删除、没有修改（要改就切走）。
  早期版本做过 focus 栈 + id + switch/edit/cancel，命令数翻倍且互相重叠，删掉了。
- `done` 是完成协议：结束 turn 并收尾 target 与 active focus。有 goal 工具时它是
  唯一的完成调用，`complete_task` 不再注入（goal 被配置关掉时才回落注入）。
- `cancel` 只放弃 target，不结束 turn；之后可以 `set` 新的 target。
- **落库**：复用 `segments` 表，`item_type` 区分 goal（显示为 target）/ focus /
  switch / extend，`until_id` 记当时的 head seq。goal 行前缀渲染成 `target[...]`，
  表里仍存 `goal` 以兼容旧数据。
- **focus 与 record 挂钩**：每次 goal 调用本身在 `entries` 里是一条 tool_call /
  tool_result；focus 行的 `until_id` 是 record seq。所以「某段工作对应哪些记录」
  可以靠 seq 区间查出来，压缩与查询都吃这份数据。
- **预算**：`Options.focus_budget_tools`（默认 30 个工具调用）+ 一次性
  `focus_extend`（默认最多 20）。超预算由 `FocusGuard`（middleware pipeline 阶段）
  拒绝非 goal 调用，并提示「切下一个 focus，或 extend 一次」。底层只是计数，没有
  改变执行语义。

## context：压缩期的结构化写入

- 九个 section（objective / requirements / decisions / completed / active /
  blocked / next_move / relevant_files / important_context），`write` 后写覆盖，
  `drop` 清空，`show` 查看草稿或编译后的定稿，`commit` 定稿。
- 定稿是**纯文本**：编译时剥掉 `[seq=N]` / `[focus=K]` 引用、去掉 markdown 标题、
  压缩空行。索引块不进正文。
- 引用校验：`[seq=N]` 必须是本次压缩范围内真实存在的 record id，`[focus=K]` 必须是
  声明过的 focus。支持 `[seq=10-15]` / `[seq=10..15]` 区间与逗号合并写法，展开后
  逐个校验（倒序、跨度 >1000、越界都报错）。
- 内部会话跨压缩续写：上一份定稿作为 `PRIOR HANDOFF CONTEXT`，新摘要是在它基础上
  更新而不是从零开始——否则第二次压缩会丢掉目标（真跑 TB 任务时踩到过）。
- 压缩时把当前 target/focus 状态块塞进 prompt：未完成的 goal/focus 必须带进交接。

## session_history：压缩后的读取面

- `summary(section?)`：最新压缩检查点（Summary 记录）的原文，与模型看到的
  `[context summary]` 同源；给 section 返回该段全文。早先的 overview 读的是
  `context_sections` 表的原始行（带引用、与定稿对不上），改成读 Summary 原文。
- `list(limit, offset)`：全部记录一行式索引，按 seq 升序分页，表头带总数。
- `query(pattern, limit, offset)`：类 grep 的不区分大小写子串搜索，覆盖
  输入/助手/思考/工具调用/工具结果/摘要，返回 seq + 片段 + 总数。
- `read(seq)`：单条原文。
- 解锁：只在 `last_summary(history) is not None` 时由 ToolGate 放行——压缩前的
  活动上下文就是全量，不需要它。

## help：常驻的用法查询

- `list` 列本轮可用工具的名字 + 一句话说明；`query(tool=...)` 返回完整描述、示例与
  参数表（名字、类型、必需/可省、枚举值、说明）。
- 不走门控，任何时刻都在。数据来自 agent loop 组好的 `ctx.sent_tools`，所以它列出的
  就是这一轮真能调的工具（含 gate 解锁的 session_history、注入的 complete_task）。
- 存在的理由：小模型参数报错后会反复瞎调。help 让它能自己查参数名/枚举/可选性。

## 空值参数口径（重要，改动前先读 `common/args.py`）

模型常把「参数可省略」误解成「传空串 ""」，而不是「不传这个 key」。于是可选参数变成
`""`，要么类型校验失败（integer 收到 ""），要么被当成有效空字符串（`section=""` 去
找一个叫空串的段），一直调用不出来，模型就陷入重复调用的幻觉循环。

约定：**空串 / 纯空白 / null 一律等于没传**。

- 可选参数：dispatch 校验前由 `drop_omitted_optional` 删掉，按默认值走（可省就忽略）。
- 必填参数：不删，由 `validate_arguments` 报 `missing "x"`（不可以省就报错）。
- `parse_args` 把空 `arguments` 当 `{}`；`arg_string` 把空串归一到 None 作为兜底。

## 工具描述怎么写

工具描述会进 system prompt，是模型唯一的说明书：

- 用自然语言散文写清「这是什么工具、用来干嘛、每个 action 怎么传参、注意事项」，
  参照 `read` / `grep` / `write` 的写法；不要用分号列表硬凑。
- 描述必须与实现一致（参数名、默认值、边界、报错条件）。`goal` 的 extend 上限用
  `__EXTEND_MAX__` 占位，实例化时按 `Options.focus_extend_tools` 填实际值。
- 描述里给至少一个 `{"action":...}` 示例。

## 连续失败的提醒

连续 3 次工具调用失败（成功一次清零）→ 下一次模型请求带 reminder：别重复同一调用，
先 `help(action="query", tool=...)` 看描述、检查必填参数、可选参数不要传空串。
实现：`agent_loop` 的 `ctx.tool_failures` + `REMINDER_TOOL_FAILURES`。

## 验证方式

- 单测：`tests/g1_harness_tools/`、`tests/g2_harness_runtime/`（479 个）。
- 真模型工具调用评测：`scripts/tool_call_eval.py` —— 15 个场景（goal×5、
  session_history×5、context×3、help×2），模型写 tool_call，代码逐条校验
  （工具名 → 期望 action → JSON → 空值清理 → schema → invoke 不 failed）。
  用 AMD `Qwen4-35B-A3B` 跑到 15/15。
- 压缩链路冒烟：`scripts/smoke_compaction.py`（真模型，DB 读回定稿）。
