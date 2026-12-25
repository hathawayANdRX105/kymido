-- 测活提示词默认预设：kind=channels.probe_prompt，body 即探测请求的用户 prompt。
-- 来源：wildtoken 的 model_test_prompt_templates 种子（internal/db/sql.go）。
-- 只补缺的种子（按 name 判重），同名被用户改过/删过都不会再回来。
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.probe_prompt', '模型能力概览', '请用中文说明你当前使用的模型名称、两项主要能力，以及用户提交复杂任务时应提供的关键信息。使用自然段，不要使用表格、工具或外部引用。总回复不超过 120 个汉字。', 'text',
       strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.probe_prompt' AND name = '模型能力概览');
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.probe_prompt', '代码审查', '请审查以下需求的实现风险：一个 HTTP API 需要支持鉴权、超时、错误处理和请求日志。用三条简短建议说明优先级和原因，不要编造未提供的事实。', 'text',
       strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.probe_prompt' AND name = '代码审查');
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.probe_prompt', '问题排查', '请给出排查 API 请求失败的步骤。按网络、认证、请求格式、上游响应四个方面排序，每项一句，并说明最先应收集的证据。', 'text',
       strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.probe_prompt' AND name = '问题排查');
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.probe_prompt', '结构化摘要', '请用三条要点总结：如何把一项复杂工程任务拆分为可验证的步骤。每条不超过 30 个汉字，不要使用表格。', 'text',
       strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.probe_prompt' AND name = '结构化摘要');
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.probe_prompt', '中文问答', '请用中文解释为什么客户端超时不一定代表上游服务故障。给出一个简短例子，并说明日志中应重点查看哪些字段。', 'text',
       strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.probe_prompt' AND name = '中文问答');
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.probe_prompt', '工单信息抽取', '阅读下列工单摘要：用户在周一上午提交订单，支付成功后页面仍显示待付款，客服已确认未重复扣款。请提取时间、现象、已知事实和下一步核查项，按四行中文输出；不得补充未提供的原因。', 'text',
       strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.probe_prompt' AND name = '工单信息抽取');
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.probe_prompt', '用户向改写', '将下面的产品说明改写为面向普通用户的两段中文：系统会在请求失败后按固定间隔重试三次，并记录每次状态码。要求保留事实、避免技术缩写、每段不超过45个汉字，末尾给出一个简短标题。', 'text',
       strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.probe_prompt' AND name = '用户向改写');
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.probe_prompt', '指标计算', '根据以下数据计算并解释结果：某服务一分钟收到240个请求，其中12个返回5xx，18个因客户端取消，其余成功。请给出成功率和服务端错误率，保留一位小数，并用两句话说明计算口径。', 'text',
       strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.probe_prompt' AND name = '指标计算');
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.probe_prompt', '发布风险评估', '请判断以下发布方案是否存在风险：先停掉旧版本全部实例，再启动新版本，健康检查失败时由人工回滚。列出三个最重要的风险及对应改进，每条包含“风险：”和“改进：”，不要假设额外基础设施。', 'text',
       strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.probe_prompt' AND name = '发布风险评估');
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.probe_prompt', 'JSON结构化输出', '请把零散信息整理成 JSON，字段固定为 title、priority、owner、next_step：任务是修复登录超时；优先级高；负责人小林；先收集失败请求的时间范围和状态码。只输出合法 JSON，不要使用 Markdown 代码块。', 'text',
       strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.probe_prompt' AND name = 'JSON结构化输出');
