# PR 计划：压缩会话化 + 分段索引 + 条件解锁工具（wt/compaction-session）

目标：把一次 S3/S5 压缩当成**一次受控的内部会话**来处理。摘要模型只能通过
会话工具读写结构化产物，后端在工具层校验一切索引引用——**LLM 传入假 seq 会
直接失败**，虚报从机制上不可能进入落库数据。分段（segments）作为一等产物由
模型**声明**，而不是事后重建。

## 与 graff / omp / langchain 的定位

- 双向校验：摘要里每条 seq 引用都过 `Storage` 查询，查无此条目 → 工具返回
  失败 → 模型重试或放弃该条。比 graff 的「文本可用性门」（事后校验）强一档。
- 节点工作流：不引入 LangGraph 运行时。`segments` 的生命周期
  （active → superseded）承担「当前目标 / 焦点转移」的显式声明，
  todo-list 工具是它的载体。
- 子代理：独立工作会话，共用工具协议，之后接（本期不做运行时）。

## 阶段 0 — 前置基建（tools 编排 + 状态机）

1. **工具编排/解锁能力**（g1_harness_tools / g2_harness_runtime）
   - `ToolsetSpec`：每 turn 组装工具时按 `ToolGate` 过滤；
     `ToolGate = (name, requires: set[str], config_key)`，requires 指向
     feature flag（如 `compaction_tooling`）。
   - 状态机解锁点：`Agent._preparing` 组装 `ctx.sent_tools` 时读当前
     `history`（有无未过期 Summary）决定解锁集合；本 PR 内压缩工具由此解锁。
   - 为阶段 3 的「内部会话」准备：内部会话临时**替换**工具集（编排能力
     收敛到少数几个结构化写入工具），复用同一个 ToolsetSpec 机制。
2. **todo/segment 声明工具（正常对话期可用）**
   - `plan` 工具：`start(title, brief?)` / `update(id, title?, brief?,
     status)` / `finish(id)` / `list()`。
   - 落库：`segments` 表（schema v10 迁移，g1_harness_storage/migrations），
     字段 `session_id, id, from_seq, to_seq, title, brief, status, created_at,
     updated_at`。start 时 from_seq=当前 next_seq-1，update/finish 时刷新
     to_seq=当前 head。状态机：active → superseded（新 start 把旧 active 置
     superseded，实现「转移焦点」）/ done。
   - 正常对话期由**解锁门控**决定是否可用（默认开，配置可关）——这就是
     「类似 todo 的内置」，但比 todo 多了 seq 边界：压缩时不用猜。
3. **压缩期工具白名单**
   - `Control` 加 `internal: bool`；`prepare_tools` 在 internal 会话里
     只暴露阶段 2 的写入工具。

## 阶段 1 — segments 表 + 存储 API（g1_harness_storage）

- migration v10：如上表；`load_segments(session_id)`、`add_segment(...)`、
  `update_segment(...)`、`clear_segments_after(session_id, cutoff_seq)`
  （rewind/fork 时清越界段）。
- `rewind`/`fork_session`/`checkout` 接入 clear_segments_after。
- 归档快照（session_archives）带上 segments 行（archive.Entry 加 kind）。

## 阶段 2 — 压缩会话化（g1_harness_context + g2_harness_runtime）

1. **内部会话编排**（新模块 `compaction_session.py`）：
   - S3/S5 触发时不起「单发 prompt 等全文」的请求，而是起一个
     **最多 N 轮的内部 Agent 循环**：模型通过工具逐步写出产物，结束用
     `commit` 握手（复用完成协议的思路：没 commit = 失败，保持原历史）。
   - 工具（仅内部会话可见，全部走后端校验）：
     - `write_summary(text)`：唯一允许写摘要的工具；成功后内部会话状态
       置 summary-ready。
     - `add_segment(title, brief, from_seq, to_seq, bullets)`：
       校验 0 <= from_seq < to_seq <= 本次压缩范围上界，且区间内
       entries 存在（Storage 查询）；失败返回具体错误（"seq 137 not in
       compactable range [3, 96)"），模型可重试。
     - `add_item(segment_id, seq, note)`：段内条目说明（你格式的 x1/x2/x3），
       seq 必须落在该段区间且为真实条目。
     - `commit()`：全部校验通过才允许；把 summary + segments + items
       一次性落库（Storage 事务），写 `Summary{until}` 记录到真实历史。
   - 校验不通过 → 工具失败，循环继续；轮数耗尽/取消 → 整体放弃，
     保持原历史（S5 失败语义与现状一致：不阻塞对话）。
2. **prompt 改造**（stage3/stage5 的 _INSTRUCTION）：
   - 摘要请求改为说明工具协议（"通过 write_summary 提交摘要，
     add_segment/add_item 建立可寻址分段"）；
   - 补 graff persists_note：文件都在盘上、记路径别抄内容；
     原文保留在会话库、可按 seq 查回；
   - 权威边界句：摘要/分段是历史背景，与后续消息冲突时以后者为准。
3. **seq 锚点渲染**：`stage0_checkpoint.render_for_summary` 每行加
   `[seq=N]` 前缀（LLM 只能引用真实存在的锚点，配合工具校验闭环）。
4. **格式**：bullets 只存 `items` 表（segment_id, seq, note）；
   「在xxx做什么 + 列表」是查询时的投影，不单独落库。

## 阶段 3 — 条件解锁查询工具（g1_harness_tools + 阶段 0 的门控）

- `session_history` 工具，三个 action，光标分页：
  - `overview`：分段列表（title/brief/seq 区间/status）；
  - `entries(segment_id, cursor)`：段内条目一行式
    `[seq=N] tool read(path) ⇒ ok · 31 lines`（零模型渲染，view 层复用）；
  - `entry(seq)`：单条全文（含 summary 条目的展开）。
- 解锁：`last_summary(history) is not None` 时 ToolsetSpec 放行
  （压缩发生前活上下文即全量，无需工具——graff 的 gating 结论）。
- description 里写用法（三级寻址：overview → entries → entry），
  不加 system prompt 分支。
- prompt（系统提示动态渲染层，g1_prompt）：仅在最近一次压缩后追加一行
  「历史已压缩，可用 session_history 按 seq 查回原文」——一次性事实。

## 阶段 4 — 子代理独立会话（接口预留，本 PR 只留缝）

- 内部会话编排器（阶段 2）本身就是「受限会话」的第一实例；
- Storage/API 已按 session_id 隔离，子代理=新 session_id + 独立工具集 +
  parent_id（sessions 表加列留给后续 PR，本 PR 不加）。

## 测试（tests/ 对应子目录，全部要有 docstring）

- stage0~5 现有测试全绿；新增：
  - segments 表迁移与 API（含越界清理、归档带回）；
  - plan 工具状态机（active→superseded→done）；
  - 内部会话：假 seq 拒绝 / commit 前缺 summary 拒绝 / 轮数耗尽放弃 /
    成功路径全量落库；
  - session_history 三 action 分页与一行渲染；
  - ToolGate：压缩后解锁、rewind 后重新上锁。
- `just py-test` + `just py-check` 过；UI 不动。

## 明确不做（本 PR）

- LangGraph 运行时、后台预压缩、大文本/图片 blob ref、子代理运行时、
  UI 会话条目页。这些在后续 PR；本 PR 把它们的缝留好
  （segments 表、internal 会话、ToolGate 都是多用途基建）。
