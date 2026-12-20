import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { formatKey, i18n, t, type Locale } from './index.svelte.js'
import enResources from './locales/en.json'
import zhResources from './locales/zh.json'

const originalLocale = i18n.current
type ResourceExpectation = readonly [key: string, english: string, chinese: string]

function expectResources(cases: readonly ResourceExpectation[], locale: Locale): void {
	for (const [key, english, chinese] of cases) {
		expect(t(key), `${locale}: ${key}`).toBe(locale === 'en' ? english : chinese)
	}
}

afterEach(() => {
	i18n.current = originalLocale
})

describe.each(['en', 'zh'] as const)('当前页面的资源 (%s)', (locale) => {
	beforeEach(() => {
		i18n.current = locale
	})

	// Purpose：仍存在的页面与导航资源必须能解析，而不是暴露点号键。
	// Scenario：每个已实现域请求自己的标题与导航文案。
	// Acceptance：真实解析器返回所选语言文案。
	it('解析各已实现页面的标题与导航', () => {
		expectResources(
			[
				['relay.channels.title', 'Channels', '渠道'],
				['relay.aliases.title', 'Model aliases', '模型别名'],
				['relay.aliases.routing.title', 'Model routing', '模型路由'],
				['relay.overview.title', 'Overview', '总览'],
				['relay.presets.title', 'Presets', '预设'],
				['harness.models.title', 'Select model', '选择模型'],
				['harness.sessions.title', 'Sessions', '会话'],
				['relay.nav.group.insights', 'Overview', '总览'],
				['relay.nav.group.admin', 'Admin', '管理'],
				['relay.nav.group.presets', 'Presets', '预设'],
				['relay.nav.item.channels', 'Channels', '渠道'],
				['relay.nav.item.aliases', 'Aliases', '别名'],
				['relay.nav.section.presets', 'Preset kinds', '预设种类'],
			],
			locale,
		)
	})

	// Purpose：控件、传输错误与操作反馈需要可用的本地化资源。
	// Scenario：分页、保存/取消、刷新反馈与 API 错误请求其真实键。
	// Acceptance：共享文案通过 t() 解析，且不使用字典 mock。
	it('解析控件、占位文案与操作反馈', () => {
		expectResources(
			[
				['common.prev', 'Previous', '上一页'],
				['common.next', 'Next', '下一页'],
				['common.save', 'Save', '保存'],
				['common.close', 'Close', '关闭'],
				['common.scroll_navigation', 'Section navigation', '分区导航'],
				['relay.common.cancel', 'Cancel', '取消'],
				['relay.common.processing', 'Working…', '处理中…'],
				['relay.channels.notice.created', 'Created', '已创建'],
				['kit.chat.chain', 'Work log', '工作记录'],
				['kit.chat.worked', 'Finished', '运行结束'],
				[
					'auth.storage_unavailable',
					'Unable to save this login session in browser storage.',
					'无法在浏览器存储中保存本次登录会话。',
				],
				['relay.api.decode_failed', 'Response is not valid JSON', '响应不是合法 JSON'],
				['relay.api.session_expired', 'Session expired, please sign in again', '登录已过期，请重新登录'],
				['relay.api.transport_failed', 'Network request failed', '网络请求失败'],
			],
			locale,
		)
	})

	// Purpose：被拒绝的表单输入必须暴露校验指引，而不是资源标识符。
	// Scenario：渠道与别名编辑器请求其真实的必填/数值校验键。
	// Acceptance：t() 返回语言对应的消息。
	it('解析编辑器的校验消息', () => {
		expectResources(
			[
				['relay.channels.form.name_required', 'Channel name is required', '请填写渠道名称'],
				[
					'relay.channels.form.keys_required',
					'Creating a channel requires at least one key',
					'创建渠道至少需要一个密钥',
				],
				['relay.channels.form.base_url_required', 'Base URL is required', '请填写 Base URL'],
				[
					'relay.aliases.form.context_invalid',
					'Context window must be an integer greater than or equal to 0',
					'上下文窗口必须是大于等于 0 的整数',
				],
				[
					'relay.aliases.form.price_invalid',
					'Prices must be non-negative and the multiplier must be greater than 0',
					'价格必须是非负数，倍率必须大于 0',
				],
				['relay.aliases.form.owner_required', 'Owner is required', '请填写归属'],
			],
			locale,
		)
	})

	// Purpose：路由编辑器与预设种类按变量拼出有限的运行时键。
	// Scenario：每个分层策略、分层操作与预设种类都在运行时解析。
	// Acceptance：键能解析，且占位符由真实格式化器保留。
	it('解析路由与预设种类的运行时键', () => {
		expectResources(
			[
				['relay.aliases.routing.strategy_desc', 'Choose how layers are distinguished', '选择分层的区分方式'],
				['relay.aliases.routing.same_layer', 'Same-layer selection', '同层选择策略'],
				['relay.aliases.routing.weighted_random', 'random', '随机'],
				['relay.aliases.routing.round_robin', 'round robin', '轮询'],
				['relay.aliases.routing.sequential', 'sequential', '顺序'],
				['relay.aliases.routing.copy_route', 'Copy model name', '复制模型名'],
				['relay.presets.kind.descriptions', 'Alias descriptions', '别名描述'],
				['relay.presets.kind.headers', 'Request headers', '请求头'],
				['relay.presets.kind.probe_prompt', 'Probe prompt', '测活提示词'],
				['relay.presets.kind.routing', 'Alias routing', '别名路由'],
				['relay.presets.kind.model_config', 'Model config', '模型配置'],
			],
			locale,
		)
		expect(formatKey('relay.aliases.routing.add_tier_with', { strategy: 'context' })).toBe(
			locale === 'en' ? 'Add context layer' : '新建 context 分层',
		)
		expect(formatKey('relay.aliases.routing.route_number', { value: 2 })).toBe(
			locale === 'en' ? 'Route #2' : '路由 #2',
		)
		expect(formatKey('relay.aliases.routing.priority_preset', { value: 3 })).toBe(
			locale === 'en' ? 'Set priority to 3' : '将优先级设为 3',
		)
	})

	// Purpose：总览选择器按天数拼出有限的键。
	// Scenario：每个允许的天数范围都在运行时解析。
	// Acceptance：三个范围标签都选中正确的语言。
	it('解析总览时间范围', () => {
		for (const [days, english, chinese] of [
			[7, 'Last 7 days', '近 7 天'],
			[30, 'Last 30 days', '近 30 天'],
			[90, 'Last 90 days', '近 90 天'],
		] as const) {
			expect(t(`relay.overview.chart.range_${days}`)).toBe(locale === 'en' ? english : chinese)
		}
	})

	// Purpose：分页文案必须保留全部三个具名取值以及该语言的句子顺序。
	// Scenario：一个完整的中间页与一个不完整的末页格式化真实的用量资源。
	// Acceptance：formatKey() 替换每个占位符，而不仅仅是键存在或语言集合匹配。
	it('用全部提供的分页取值格式化用量区间', () => {
		expect(
			formatKey('relay.usage.pagination.range', {
				from: 21,
				to: 40,
				total: 57,
			}),
		).toBe(locale === 'en' ? '21–40 of 57' : '第 21–40 条，共 57 条')
		expect(
			formatKey('relay.usage.pagination.range', {
				from: 41,
				to: 57,
				total: 57,
			}),
		).toBe(locale === 'en' ? '41–57 of 57' : '第 41–57 条，共 57 条')
	})

	// Purpose：插值不得破坏既有的总览图表句子。
	// Scenario：天数与总额进入真实格式化器。
	// Acceptance：调用方取值得以保留，且句子保留语言特有的词序。
	it('保留总览图表的插值', () => {
		expect(
			formatKey('relay.overview.chart.description', {
				days: 7,
				total: '$12.50',
			}),
		).toBe(locale === 'en' ? '$12.50 over the last 7 days' : '近 7 天共 $12.50')
	})
})

// Purpose：资源在键被解析时选取，而不是冻结在导入时的语言。
// Scenario：对同一个页面标题依次请求 en -> zh -> en。
// Acceptance：真实语言持有者改变结果，且测试随后恢复原状态。
it('切换公开语言状态后选用新增资源', () => {
	i18n.current = 'en'
	expect(t('relay.channels.title')).toBe('Channels')
	i18n.current = 'zh'
	expect(t('relay.channels.title')).toBe('渠道')
	i18n.current = 'en'
	expect(t('relay.channels.title')).toBe('Channels')
})

// Purpose：渠道卡片的新指标标签在两种已实现的语言下都能解析。
// Scenario：精修后的卡片请求探针/账本指标标题与时间窗口。
// Acceptance：不泄漏点号键，且中文文案与已确认的卡片一致。
it.each(['en', 'zh'] as const)('渠道卡片指标标签 (%s)', (locale) => {
	i18n.current = locale
	// TPS 是共享缩写；应断言资源存在，而不是依赖一个
	// 在语言键缺失时会看起来相同的译文。
	const table = locale === 'en' ? enResources : zhResources
	expect(table.relay.channels.card.tps).toBe('TPS')
	expect(table.relay.channels.card.tps_value).toBe('{value}/s')
	expectResources(
		[
			['relay.channels.card.success_rate', 'Success rate', '成功率'],
			['relay.channels.card.cache_rate', 'Cache rate', '缓存率'],
			['relay.channels.card.usage', 'Usage', '用量'],
			[
				'relay.channels.card.probe_window',
				'Last 30 days, up to 30 probes',
				'最近 30 天，最多 30 次探测',
			],
			['relay.channels.card.usage_window', 'All consumption logs', '全部消费日志'],
		],
		locale,
	)
})
