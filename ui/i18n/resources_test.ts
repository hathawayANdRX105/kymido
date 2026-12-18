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

describe.each(['en', 'zh'] as const)('已实现页面的资源 (%s)', (locale) => {
	beforeEach(() => {
		i18n.current = locale
	})

	// Purpose：嵌套的页面资源必须能解析，而不是暴露点号键或英文的中文回退。
	// Scenario：每个已实现的域请求自己的标题。Acceptance：真实解析器返回所选语言文案。
	it('解析各已实现页面的标题', () => {
		expectResources(
			[
				['auth.login_title', 'Welcome back', '欢迎回来'],
				['auth.signup_title', 'Welcome aboard', '欢迎加入'],
				['relay.channels.title', 'Channels', '渠道'],
				['relay.aliases.title', 'Model aliases', '模型别名'],
				['relay.aliases.routing.title', 'Model routing', '模型路由'],
				[
					'relay.aliases.routing.strategy_desc',
					'Choose how layers are distinguished',
					'选择分层的区分方式',
				],
				['relay.aliases.routing.same_layer', 'Same-layer selection', '同层选择策略'],
				['relay.aliases.routing.weighted_random', 'random', '随机'],
				['relay.aliases.routing.route_actions', 'Route actions', '路由操作'],
				['relay.aliases.routing.copy_route', 'Copy model name', '复制模型名'],
				['relay.aliases.routing.add_tier_with', 'Add {strategy} layer', '新建 {strategy} 分层'],
				['relay.aliases.routing.route_number', 'Route #{value}', '路由 #{value}'],
				['common.close', 'Close', '关闭'],
				['relay.aliases.routing.round_robin', 'round robin', '轮询'],
				['relay.aliases.routing.sequential', 'sequential', '顺序'],
				[
					'relay.aliases.routing.priority_preset',
					'Set priority to {value}',
					'将优先级设为 {value}',
				],
				[
					'relay.aliases.routing.priority_duplicate',
					'Priority {value} is already used by another layer.',
					'优先级 {value} 已被其他分层使用。',
				],
				[
					'relay.channels.form.models_route_note',
					'These mappings make upstream models available. Configure alias layers and selection in the alias editor.',
					'此处的映射用于提供可选上游模型；请在别名编辑器中配置路由分层和选择策略。',
				],
				['relay.models.title', 'Models', '模型总览'],
				['relay.users.title', 'Users', '用户'],
				['relay.keys.title', 'API keys', '密钥'],
				['relay.usage.title', 'Usage', '用量'],
				['relay.overview.title', 'Overview', '总览'],
				['relay.overview.section.metrics', 'Usage overview', '用量概览'],
				['relay.leaderboard.title', 'Leaderboard', '排行榜'],
				['relay.rewards.title', 'Rewards', '邀请'],
				['relay.gwHealth.title', 'Gateway health', '网关健康'],
				['relay.system.title', 'System', '系统'],
				['relay.settings.title', 'Account settings', '账户设置'],
			],
			locale,
		)
	})

	// Purpose：通用控件、共享表单默认值与操作结果需要可用的本地化资源。
	// Scenario：筛选、分页、创建/保存/删除与刷新反馈请求其真实键。
	// Acceptance：既有的共享文案与新增的页面文案都能通过 t() 解析，且不使用字典 mock。
	it('解析控件、占位文案与操作反馈', () => {
		expectResources(
			[
				['common.filter', 'Filter', '筛选'],
				['common.prev', 'Previous', '上一页'],
				['common.next', 'Next', '下一页'],
				['common.save', 'Save', '保存'],
				['common.scroll_navigation', 'Section navigation', '分区导航'],
				['common.total', 'items', '条'],
				['common.back_to_top', 'Back to top', '返回顶部'],
				['common.go_to_bottom', 'Go to bottom', '直接到底部'],
				['relay.common.cancel', 'Cancel', '取消'],
				['relay.common.processing', 'Working…', '处理中…'],
				['relay.users.dialog.create_title', 'Create user', '创建用户'],
				['relay.users.notice.created', 'User created', '用户已创建'],
				['relay.users.notice.saved', 'User saved', '用户已保存'],
				['relay.channels.notice.created', 'Created', '已创建'],
				['relay.keys.table.regenerate', 'Regenerate key', '重新生成密钥'],
				['relay.keys.notice.deleted', 'Deleted', '已删除'],
				['relay.settings.changePassword', 'Change password', '修改密码'],
				['relay.settings.notice.saved', 'Saved', '已保存'],
				['relay.gwHealth.notice.refresh', 'Health refreshed', '健康状态已刷新'],
				['kit.chat.chain', 'Work log', '工作记录'],
				['kit.chat.worked', 'Finished', '运行结束'],
			],
			locale,
		)
	})

	// Purpose：邀请页是最后一个仍依赖回退语言文案的已实现页面。
	// Scenario：在每种受支持的语言下请求每个页面与对话框的标签。
	// Acceptance：全部 24 个键都能解析，且共享的关闭控件有本地化的无障碍文案。
	it('解析完整的邀请页与对话框资源', () => {
		expectResources(
			[
				['relay.rewards.title', 'Rewards', '邀请'],
				[
					'relay.rewards.description',
					'View wallet balances, referral rewards and top-up records',
					'查看钱包余额、邀请奖励与充值记录',
				],
				['relay.rewards.refresh', 'Refresh', '刷新'],
				['relay.rewards.wallet', 'Wallet', '钱包'],
				['relay.rewards.available', 'Available balance', '可用余额'],
				['relay.rewards.loading', 'Loading…', '加载中…'],
				['relay.rewards.referral', 'Referrals', '邀请'],
				['relay.rewards.invites', 'Invites', '邀请人数'],
				['relay.rewards.reward', 'Total rewards', '累计奖励'],
				['relay.rewards.topupRecords', 'Top-up records', '充值记录'],
				['relay.rewards.redeem', 'Redeem', '兑换'],
				['relay.rewards.col.order', 'Order', '订单号'],
				['relay.rewards.col.amount', 'Amount', '金额'],
				['relay.rewards.col.state', 'Status', '状态'],
				['relay.rewards.col.created', 'Created', '创建时间'],
				['relay.rewards.col.name', 'User', '用户'],
				['relay.rewards.col.joined', 'Joined', '加入时间'],
				['relay.rewards.col.reward', 'Reward', '奖励'],
				['relay.rewards.noTopup', 'No top-up records', '暂无充值记录'],
				['relay.rewards.invitees', 'Invitees', '受邀用户'],
				['relay.rewards.noInvitees', 'No invitees yet', '暂无受邀用户'],
				['relay.rewards.dialog.title', 'Redeem code', '兑换码'],
				[
					'relay.rewards.dialog.hint',
					'Enter a redemption code to add credit to your account.',
					'输入兑换码，将对应额度添加到账户。',
				],
				['relay.rewards.dialog.placeholder', 'Enter redemption code', '请输入兑换码'],
				['common.close', 'Close', '关闭'],
			],
			locale,
		)

		const table = locale === 'en' ? enResources : zhResources
		expect(Object.keys(table.relay.rewards)).toHaveLength(16)
		expect(Object.keys(table.relay.rewards.col)).toHaveLength(7)
		expect(Object.keys(table.relay.rewards.dialog)).toHaveLength(3)
		if (locale === 'en') {
			const values = JSON.stringify(enResources.relay.rewards)
			expect(values).not.toMatch(/[\u3400-\u9fff]/u)
		}
	})

	// Purpose：被拒绝的表单输入必须暴露校验指引，而不是资源标识符。
	// Scenario：认证与已实现的编辑器请求其真实的必填/数值校验键。
	// Acceptance：t() 返回语言对应的消息，包括新覆盖的两条用户校验。
	it('解析认证与编辑器的校验消息', () => {
		expectResources(
			[
				['auth.password_mismatch', 'Passwords do not match.', '两次输入的密码不一致。'],
				['relay.channels.form.name_required', 'Channel name is required', '请填写渠道名称'],
				[
					'relay.channels.form.keys_required',
					'Creating a channel requires at least one key',
					'创建渠道至少需要一个密钥',
				],
				[
					'relay.aliases.form.context_range_invalid',
					'Context window must be an integer between 0 and 1100000, or empty to clear.',
					'上下文窗口必须是 0 到 1100000 之间的整数，留空可清除。',
				],
				['relay.users.form.username_required', 'Username is required', '请填写用户名'],
				['relay.users.form.password_required', 'Password is required', '请填写密码'],
				[
					'relay.keys.form.quota_range_invalid',
					'Quota must be an integer from 0 to 9007199254740991; blank means 0.',
					'额度需为 0–9007199254740991 的整数，留空为 0。',
				],
			],
			locale,
		)
	})

	// Purpose：最终定价、创建指引与用户缺失反馈需要本地化的运行时资源。
	// Scenario：已完成别名/分组/用户消费方在各语言下请求其新引入的键。
	// Acceptance：真实解析器提供完整指引，而不是点号键或回退语言文案。
	it('解析定价校验、创建指引与用户缺失反馈', () => {
		expectResources(
			[
				[
					'relay.aliases.form.pricing_invalid',
					'Prices must be finite, non-negative numbers.',
					'价格必须是有限的非负数。',
				],
				[
					'relay.users.form.user_missing',
					'This user is no longer available. Refresh the list and try again.',
					'该用户已不可用，请刷新列表后重试。',
				],
			],
			locale,
		)
	})

	// Purpose：只按字面量清点的清单不得漏掉有限的运行时计算状态键。
	// Scenario：所有当前网关状态与模型健康状态都在运行时构造页面的点号键。
	// Acceptance：每个枚举状态在每种受支持的语言下都能解析，而不是显示其键。
	it('解析枚举的网关与模型状态', () => {
		for (const [state, english, chinese] of [
			['cooling', 'Cooling down', '冷却中'],
			['slow_start', 'Slow start', '缓启动'],
			['ok', 'Ready', '就绪'],
		] as const) {
			expect(t(`relay.gwHealth.state.${state}`)).toBe(locale === 'en' ? english : chinese)
		}
		for (const [state, english, chinese] of [
			['healthy', 'Running', '运行中'],
			['unstable', 'Unstable', '波动'],
			['unavailable', 'Unavailable', '不可用'],
		] as const) {
			expect(t(`relay.models.health.${state}`)).toBe(locale === 'en' ? english : chinese)
		}
	})

	// Purpose：模型协议投影与总览选择器间接消费有限的键。
	// Scenario：受支持的协议标签与每个允许的天数范围都在运行时解析。
	// Acceptance：品牌名保持原样，自定义协议被翻译，且三个范围标签都选中正确的语言。
	it('解析投影出的协议与总览时间范围', () => {
		expectResources(
			[
				['relay.models.protocol.openai', 'OpenAI', 'OpenAI'],
				['relay.models.protocol.anthropic', 'Anthropic Messages', 'Anthropic Messages'],
				['relay.models.protocol.gemini', 'Google Gemini', 'Google Gemini'],
				['relay.models.protocol.azure', 'Azure OpenAI', 'Azure OpenAI'],
				['relay.models.protocol.passthrough', 'Custom', '自定义'],
			],
			locale,
		)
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

	// Purpose：范围内的新增不得破坏既有的模型/总览插值资源。
	// Scenario：模型名、上游数量与消费/天数值进入真实格式化器。
	// Acceptance：调用方取值得以保留，且每个既有句子都保留其语言特有的词序。
	it('保留既有的模型与总览插值', () => {
		expect(formatKey('relay.models.open_model', { name: 'demo-model' })).toBe(
			locale === 'en' ? 'View model demo-model' : '查看模型 demo-model',
		)
		expect(formatKey('relay.models.channels', { count: 12 })).toBe(
			locale === 'en' ? '12 upstreams' : '12 个上游',
		)
		expect(
			formatKey('relay.overview.chart.description', {
				days: 7,
				total: '$12.50',
			}),
		).toBe(locale === 'en' ? '$12.50 over the last 7 days' : '近 7 天共 $12.50')
	})
})

// Purpose：资源在键被解析时选取，而不是冻结在导入时的语言。
// Scenario：对同一个新覆盖的页面标题依次请求 en -> zh -> en。
// Acceptance：真实语言持有者改变结果，且测试随后恢复原状态。
it('切换公开语言状态后选用新增资源', () => {
	i18n.current = 'en'
	expect(t('relay.users.title')).toBe('Users')
	i18n.current = 'zh'
	expect(t('relay.users.title')).toBe('用户')
	i18n.current = 'en'
	expect(t('relay.users.title')).toBe('Users')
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
