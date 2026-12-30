import { LLM_ICON_DEFINITIONS, type LlmIconDefinition, type LlmIconName } from './llm/registry.js'

export { parseLlmIconName } from './llm/registry.js'
export type { LlmIconName } from './llm/registry.js'

// 按使用语义分组；同一图形可同时用于导航入口和数据展示。
// 普通字形由 ./glyphs.ts 按需加载，LLM 图标由 ./llm/registry.ts 静态内联。

/// action 分组的字形名。
const ACTION_NAMES = {
	archive: true,
	'arrow-down': true,
	'arrow-left': true,
	'arrow-up': true,
	'arrow-up-right': true,
	brain: true,
	check: true,
	'chevron-down': true,
	'chevron-right': true,
	'chevrons-up-down': true,
	'circle-help': true,
	'help-square-rounded': true,
	'keyframe': true,
	'keyframe-plus-in': true,
	'bright-star': true,
	'report-search': true,
	copy: true,
	eraser: true,
	eye: true,
	'eye-off': true,
	'file-text': true,
	filter: true,
	goal: true,
	loader: true,
	'loader-circle': true,
	'log-out': true,
	mic: true,
	'more-horizontal': true,
	moon: true,
	pencil: true,
	plus: true,
	power: true,
	'refresh-cw': true,
	'rotate-ccw': true,
	save: true,
	search: true,
	sun: true,
	terminal: true,
	'trash-2': true,
	wrench: true,
	x: true,
	'chevron-up': true,
	circle: true,
	'corner-down-left': true,
	minus: true,
	square: true,
} as const

/// navigation 分组的字形名。
const NAVIGATION_NAMES = {
	activity: true,
	'badge-check': true,
	box: true,
	'chart-bar': true,
	cpu: true,
	'credit-card': true,
	folder: true,
	gift: true,
	hash: true,
	key: true,
	'key-round': true,
	layers: true,
	'layout-grid': true,
	'messages-square': true,
	network: true,
	package: true,
	'panel-left': true,
	'panel-right': true,
	route: true,
	server: true,
	settings: true,
	shield: true,
	signpost: true,
	sparkles: true,
	tag: true,
	trophy: true,
	user: true,
	users: true,
	wallet: true,
} as const

/// data 分组的字形名。
const DATA_NAMES = {
	activity: true,
	'alert-circle': true,
	'chart-bar': true,
	'chart-column': true,
	'circle-check': true,
	'circle-x': true,
	clock: true,
	coins: true,
	database: true,
	'dollar-sign': true,
	gauge: true,
	image: true,
	timer: true,
	'trending-down': true,
	'trending-up': true,
	type: true,
	video: true,
} as const

const LLM_NAMES = Object.fromEntries(
	LLM_ICON_DEFINITIONS.map((entry) => [entry.key, true]),
) as Record<LlmIconDefinition['key'], true>

export const ICON_GROUPS = {
	llm: LLM_NAMES,
	action: ACTION_NAMES,
	navigation: NAVIGATION_NAMES,
	data: DATA_NAMES,
}

/// 普通字形与占位项的名称集合；LLM 标记只进 ICON_CATALOG，不进这张字形表。
export const ICON_NAMES = {
	none: true,
	...ACTION_NAMES,
	...NAVIGATION_NAMES,
	...DATA_NAMES,
}
export const ICON_CATEGORIES = ['llm', 'action', 'navigation', 'data'] as const

export type IconName = keyof typeof ICON_NAMES
export type IconCategory = (typeof ICON_CATEGORIES)[number]
export type IconFilterCategory = IconCategory | 'all'

/// 「不设置图标」的占位项名。业务键可以显式引用它。
export const NO_LOGO = 'none' as const

export type ActionIconName = keyof typeof ACTION_NAMES
export type NavigationIconName = keyof typeof NAVIGATION_NAMES
export type DataIconName = keyof typeof DATA_NAMES

export type IconSelection =
	| { category: 'llm'; name: LlmIconName }
	| { category: 'action'; name: ActionIconName }
	| { category: 'navigation'; name: NavigationIconName }
	| { category: 'data'; name: DataIconName }
export type IconCatalogEntry = {
	category: IconCategory
	name: IconSelection['name']
	label: string
	searchText: string
}

const ALIASES: Partial<Record<IconSelection['name'], string>> = {
	activity: 'usage 活动 用量',
	'alert-circle': 'warning alert 警告 提示',
	archive: '归档',
	'bright-star': 'context compaction handoff 上下文 压缩 交接',
	goal: 'target 目标 主线',
	'help-square-rounded': 'help 用法 帮助 查询',
	keyframe: 'focus sub-task 焦点 子任务',
	'keyframe-plus-in': 'focus extend 扩展焦点 追加任务',
	'report-search': 'session history 会话历史 历史',
	'badge-check': 'grant entitlement 授权 授予',
	'chart-bar': 'chart analytics usage 图表 统计',
	'chart-column': 'chart analytics metric 图表 指标',
	clock: 'time duration 时间 时长',
	coins: 'cost billing price 费用 账单',
	copy: 'duplicate 复制',
	cpu: 'model compute 模型 计算',
	database: 'storage data 数据库 数据',
	'file-text': 'document read 文件 文档 读取',
	filter: '筛选 过滤 filter',
	'layout-grid': 'dashboard home 总览 首页',
	'messages-square': 'chat conversation 聊天 对话',
	network: 'channel channels 网络 渠道',
	none: 'no logo empty 无图标 不设置 默认',
	package: 'product 产品 兑换码',
	pencil: 'edit 修改 编辑',
	plus: 'add create 新增 创建',
	'refresh-cw': 'reload refresh 刷新',
	route: 'routing 路由',
	save: '保存',
	search: 'find 查询 搜索',
	settings: 'configuration preference 设置 配置',
	sparkles: 'ai llm model generation 模型 生成',
	terminal: 'execute command 执行 命令',
	'trash-2': 'delete remove 删除 移除',
	'trending-down': 'decrease down 下降 减少',
	'trending-up': 'increase up 上升 增长',
	user: 'account profile 用户 账户',
	users: 'people 用户 成员',
	wrench: 'tool 工具',
	x: 'close 关闭',
}

/// 普通字形条目：组件由 ./glyphs.ts 按名懒加载。
function glyphEntry(category: IconCategory, name: string): IconCatalogEntry {
	return {
		category,
		name: name as IconSelection['name'],
		label: name,
		searchText: `${name} ${ALIASES[name as IconSelection['name']] ?? ''}`.toLowerCase(),
	}
}

/// LLM 条目：标签、厂商、型号与检索别名全部来自登记表。
function llmEntry(entry: LlmIconDefinition): IconCatalogEntry {
	return {
		category: 'llm',
		name: entry.key,
		label: entry.label,
		searchText: `${entry.key} ${entry.label} ${entry.aliases.join(' ')}`.toLowerCase(),
	}
}

const CATEGORY_ORDER: Record<IconCategory, number> = {
	llm: 0,
	action: 1,
	navigation: 2,
	data: 3,
}

export const ICON_CATALOG: readonly IconCatalogEntry[] = [
	...LLM_ICON_DEFINITIONS.map(llmEntry),
	...Object.keys(ACTION_NAMES).map((name) => glyphEntry('action', name)),
	...Object.keys(NAVIGATION_NAMES).map((name) => glyphEntry('navigation', name)),
	...Object.keys(DATA_NAMES).map((name) => glyphEntry('data', name)),
].sort(
	(a, b) =>
		CATEGORY_ORDER[a.category] - CATEGORY_ORDER[b.category] ||
		a.label.localeCompare(b.label, undefined, { sensitivity: 'base' }),
)
export function filterIconCatalog(
	query: string,
	category: IconFilterCategory = 'all',
): readonly IconCatalogEntry[] {
	const needle = query.trim().toLowerCase()
	if (!needle)
		return ICON_CATALOG.filter((entry) => category === 'all' || entry.category === category)
	const terms = needle.split(/\s+/)
	return ICON_CATALOG.filter(
		(entry) =>
			(category === 'all' || entry.category === category) &&
			terms.every((term) => entry.searchText.includes(term)),
	)
}
