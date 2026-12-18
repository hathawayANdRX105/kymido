// nav — 导航规约类型与 hash 解析（移植自 ui/shell/src/nav.rs）。
//
// 结构：domain（rail 上的一个槽位）-> section（侧边栏的一个标题）-> item（一个
// 页面）。domain 到 item 是 n:m：一个 domain 拥有多个 section，一个 section
// 拥有自己的 item。
//
// 导航 *数据* 由各 app 的 `$app-nav` 提供；本模块只保留机制：
// hash 解析、别名、默认落地页。
import type { Component } from 'svelte'
import type { NavigationIconName } from '$ui/icon/catalog.js'
import { t } from '$i18n/index.svelte.js'
import { isAdminRole } from '$api'

export type NavItem = {
	/** Hash 锚点（`#id`）——路由键与行标识二合一。 */
	id: string
	/** 文案键（`relay.nav.item.*`）；由 shell 在渲染时解析，因此切换语言会
	 * 重新渲染每个标签。 */
	labelKey: string
	/** 字面量文案（数据库支持的条目，如论坛频道名）。存在时优先于
	 * `labelKey`，由 shell 直接展示，不经 i18n 解析。 */
	label?: string
	/** 前置图标名（kit 图标注册表键）。 */
	icon: NavigationIconName
	/** 页面模块懒加载。 */
	page: () => Promise<PageModule>
	/** 页面骨架：静态导入的小组件，懒加载窗口从第一帧就渲染它。 */
	skeleton?: Component
	/** 仅管理员可见。缺省 false。 */
	requiresAdmin?: boolean
}

/** 页面模块约定：`default` 是页面；骨架由 NavItem.skeleton 静态持有。 */
export type PageModule = {
	default: Component
	/** 页面自行管理内部滚动时填满可用面板；缺省仍为普通文档流。 */
	layout?: 'fill'
}

export type NavSection = {
	/** section 锚点 id（稳定，不参与 hash 路由）。 */
	id: string
	/** section 标题键（`relay.nav.section.*`）；渲染时解析。 */
	labelKey: string
	/** section 条目：顺序即展示顺序。 */
	items: NavItem[]
}

export type NavDomain = {
	/** domain 锚点 id（稳定，不参与 hash 路由）。 */
	id: string
	/** rail 提示 / domain 名称键（`relay.nav.group.*`）。 */
	labelKey: string
	/** rail 图标：`$ui/icon/cat` 的猫形名（cat-*）或图标注册表键。 */
	icon: string
	/** domain 的 section：顺序即侧边栏 section 顺序。 */
	sections: NavSection[]
	/** 默认落地页 hash（不带 `#`）。`null`/缺省 = 第一个 section 的第一个条目；
	 * 仅当默认落地页不是它时才显式设置。 */
	defaultItem?: string | null
	/** 是否在移动端 dock 中把该 domain 作为目标展示（默认 true）。 */
	showInDock?: boolean
	/** 账户/工具域：不进 icon rail 与 dock，激活时侧栏不列页面。
	 * 仍参与路由，供用户菜单等入口直接跳转；外壳不按 domain id 判断。 */
	utility?: boolean
	/** 侧边栏是否提供搜索框（默认 true）。由导航数据决定，
	 * 外壳不按 domain id 判断。 */
	searchable?: boolean
	/** 顶栏是否渲染当前条目的 `#` 标题行（默认 false）。 */
	showItemTitle?: boolean
	/** 侧边栏标题下是否画分隔线（默认 false）。 */
	headerBordered?: boolean
	/** dock 中的特殊槽位；`center` 表示占据中央独立一格。 */
	dockPlacement?: 'center'
	/** 自定义侧边栏（如 harness 会话树）；缺省时渲染 domain 的 page sections。
	 * 与 NavItem.page 一样走懒加载，shell 不直接依赖具体页面。 */
	sidebar?: () => Promise<{
		default: Component<{
			onNavigate: (id: string) => void
			onOpenRequest?: (() => void) | null
			showShortcutHint?: boolean
			searchable?: boolean
		}>
	}>
}

/** 条目的展示文案：字面量 label 优先，否则解析文案键。
 * shell 与侧边栏共用同一条规则，避免优先级散落多处。 */
export function navItemLabel(item: NavItem): string {
	return item.label ?? t(item.labelKey)
}

/** 按角色过滤页面。页面的可见性由 NavItem 声明，外壳不按 id 判断。 */
export function filterNavDomainsForRole(domains: readonly NavDomain[], role: number): NavDomain[] {
	if (isAdminRole(role)) return domains.map((domain) => ({ ...domain }))
	return domains
		.map((domain) => ({
			...domain,
			sections: domain.sections
				.map((section) => ({
					...section,
					items: section.items.filter((item) => item.requiresAdmin !== true),
				}))
				.filter((section) => section.items.length > 0),
		}))
		.filter((domain) => domain.sections.length > 0)
}

/** 历史别名表：旧 hash 锚点（不带 `#`）→ 规范 item id。 */
export const HASH_ALIASES: ReadonlyArray<readonly [string, string]> = [
	['manage', 'users'],
	['account', 'keys'],
]

export type ResolvedRoute = {
	domain: number
	section: number
	item: number
}

/** hash →（domain 索引, section 索引, item 索引）。可带或不带 `#`；
 * 空 hash 或 `#` → 首页；别名经 HASH_ALIASES 归一；
 * 未知 → null。
 *
 * item id 优先匹配；匹配不到时接受 domain id，落到该域的默认条目
 * （`defaultItem`，否则第一个）。这样 `#forum` 这类"域根"入口不必由
 * 入口写重定向，导航数据一变就自然指向当前第一项。 */
export function resolveHash(domains: readonly NavDomain[], hash: string): ResolvedRoute | null {
	const raw = hash.startsWith('#') ? hash.slice(1) : hash
	const id = raw.split('?', 1)[0] || defaultId(domains, 0)
	if (id === null) return null
	const canonical = HASH_ALIASES.find(([from]) => from === id)?.[1] ?? id
	for (const [d, domain] of domains.entries()) {
		for (const [s, section] of domain.sections.entries()) {
			const i = section.items.findIndex((item) => item.id === canonical)
			if (i !== -1) return { domain: d, section: s, item: i }
		}
	}
	// 域根：把 domain id 解析成它的默认条目。
	for (const [d, domain] of domains.entries()) {
		if (domain.id !== canonical) continue
		const target = defaultId(domains, d)
		if (target === null) return null
		for (const [s, section] of domain.sections.entries()) {
			const i = section.items.findIndex((item) => item.id === target)
			if (i !== -1) return { domain: d, section: s, item: i }
		}
	}
	return null
}

/** hash → 归一后的规范 hash（`#id`）；未知 → null。 */
export function normalizeHash(domains: readonly NavDomain[], hash: string): string | null {
	const route = resolveHash(domains, hash)
	if (!route) return null
	return `#${domains[route.domain].sections[route.section].items[route.item].id}`
}

/** domain 索引 → 该 domain 默认页面 hash 的 id 部分（不带 `#`）。 */
export function domainDefaultHash(domains: readonly NavDomain[], d: number): string {
	return defaultId(domains, d) ?? defaultId(domains, 0) ?? ''
}

function defaultId(domains: readonly NavDomain[], d: number): string | null {
	const domain = domains[d]
	if (!domain) return null
	return domain.defaultItem ?? domain.sections[0]?.items[0]?.id ?? null
}
