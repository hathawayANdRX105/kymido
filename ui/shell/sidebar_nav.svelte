<script lang="ts">
	// SidebarNav — 可搜索的页面列表，桌面侧边栏与移动端 nav 面共用。
	// 拥有搜索查询与筛选逻辑；容器（桌面端为 kit 的 Sidebar.Root，
	// 移动端为 MobileStage 的 nav 面）决定其外围装饰。
	//
	// Ctrl/Meta+K 聚焦搜索框；onOpenRequest 让桌面 shell
	// 先展开侧边栏，让移动端 shell 滑入其面板。
	import { onDestroy, tick } from 'svelte'
	import { Tween } from 'svelte/motion'
	import { cubicOut } from 'svelte/easing'
	import { t } from '$i18n/index.svelte.js'
	import * as Sidebar from '$kit/sidebar/index.js'
	import { Icon } from '$ui/icon/index.js'
import { navItemLabel, type NavSection } from '$router/nav.js'
	import SidebarNavItem from './sidebar_nav_item.svelte'
	let {
		sections,
		activeItemId,
		onNavigate,
		onOpenRequest = null,
		showShortcutHint = true,
		searchable = true,
	}: {
		sections: NavSection[]
		activeItemId: string
		onNavigate: (id: string) => void
		onOpenRequest?: (() => void) | null
		showShortcutHint?: boolean
		searchable?: boolean
	} = $props()
	let query = $state('')
	let searchInput = $state<HTMLInputElement | null>(null)

	const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad|iPod/.test(navigator.platform)
	const searchShortcut = isMac ? '⌘K' : 'Ctrl K'

	const visibleSections = $derived.by(() => {
		const term = query.trim().toLowerCase()
		if (!term) return sections
		const matches = (text: string) => text.toLowerCase().includes(term)
		return sections
			.map((section) => ({
				...section,
				items: matches(t(section.labelKey))
					? section.items
					: section.items.filter((item) => matches(navItemLabel(item))),
			}))
			.filter((section) => section.items.length > 0)
	})
	// 整条侧栏按同一条队列入场：搜索框(0) → 各分组标题 → 菜单项依次递增，
	// 让“总览 / 控制台”与标题、搜索框连成一体，不会割裂。
	const sectionStarts = $derived.by(() => {
		const starts: number[] = []
		let offset = 1 // 0 留给搜索框
		for (const section of visibleSections) {
			if (section.labelKey) offset += 1
			starts.push(offset)
			offset += section.items.length
		}
		return starts
	})

	const reduceMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
	const searchEntrance = new Tween(0, { duration: 420, easing: cubicOut })
	const groupEntrances: Tween<number>[] = []
	let searchStarted = false

	function groupEntrance(sectionIndex: number): Tween<number> {
		while (groupEntrances.length <= sectionIndex) {
			groupEntrances.push(new Tween(0, { duration: 420, easing: cubicOut }))
		}
		return groupEntrances[sectionIndex]
	}

	$effect(() => {
		const reduced = reduceMotionQuery.matches
		if (!searchStarted) {
			searchStarted = true
			void searchEntrance.set(1, { delay: 0, duration: reduced ? 0 : 420 })
		}
		for (const [sectionIndex, section] of visibleSections.entries()) {
			if (!section.labelKey) continue
			const labelSlot = (sectionStarts[sectionIndex] ?? 1) - 1
			void groupEntrance(sectionIndex).set(1, {
				delay: reduced ? 0 : labelSlot * 55,
				duration: reduced ? 0 : 420,
			})
		}
	})

	onDestroy(() => {
		void searchEntrance.set(searchEntrance.current, { duration: 0 })
		for (const g of groupEntrances) void g.set(g.current, { duration: 0 })
	})
	// shell 按域名作为该组件的 key，因此切换域名会重新挂载它，
	// 并无需 effect 即重置查询。

	async function focusSearchOnShortcut(event: KeyboardEvent): Promise<void> {
		if (!searchable) return
		if (event.key.toLowerCase() !== 'k') return
		if (!(isMac ? event.metaKey : event.ctrlKey)) return
		if (!searchInput) return
		event.preventDefault()
		onOpenRequest?.()
		await tick()
		searchInput.focus()
	}
</script>

<svelte:window onkeydown={focusSearchOnShortcut} />

{#if searchable}
	<div
		class="sidebar-search"
		style:opacity={searchEntrance.current}
		style:transform={`translateY(${(1 - searchEntrance.current) * 8}px)`}
	>
		<div class="sidebar-search-field">
			<span class="sidebar-search-icon"><Icon name="search" size={15} /></span>
			<Sidebar.Input
				type="search"
				bind:ref={searchInput}
				bind:value={query}
				class="pl-8 pr-12 text-sm"
				aria-label={t('sidebar.search_placeholder')}
			/>
			{#if showShortcutHint}
				<kbd class="sidebar-search-kbd" aria-hidden="true">{searchShortcut}</kbd>
			{/if}
		</div>
	</div>
	{#if query.trim() && visibleSections.length === 0}
		<p class="sidebar-search-empty" role="status">{t('sidebar.search_empty')}</p>
	{/if}
{/if}
{#each visibleSections as section, sectionIndex (section.id)}
	<Sidebar.Group>
		{#if section.labelKey}
			{@const labelMotion = groupEntrance(sectionIndex)}
			<Sidebar.GroupLabel
				style={`opacity: ${labelMotion.current}; transform: translateY(${(1 - labelMotion.current) * 8}px)`}
			>
				{t(section.labelKey)}
			</Sidebar.GroupLabel>
		{/if}
		<Sidebar.GroupContent>
			<Sidebar.Menu class="gap-0.5">
				{#each section.items as item, itemIndex (item.id)}
					<SidebarNavItem
						{item}
						index={(sectionStarts[sectionIndex] ?? 0) + itemIndex}
						active={item.id === activeItemId}
						{onNavigate}
					/>
				{/each}
			</Sidebar.Menu>
		</Sidebar.GroupContent>
	</Sidebar.Group>
{/each}

<style>
	/* 搜索框：筛选当前域名的页面。在
	 * 容器的滚动区域内固定。 */
	.sidebar-search {
		position: sticky;
		top: 0;
		z-index: 1;
		margin: 0;
		padding: 0.5rem 0.5rem 0;
		background-color: var(--background);
	}
	.sidebar-search-field {
		position: relative;
	}
	.sidebar-search-icon {
		position: absolute;
		top: 50%;
		left: 0.625rem;
		transform: translateY(-50%);
		color: var(--muted-foreground);
		pointer-events: none;
	}
	.sidebar-search-kbd {
		position: absolute;
		top: 50%;
		right: 0.5rem;
		transform: translateY(-50%);
		border: 1px solid var(--border);
		border-radius: calc(var(--radius) - 3px);
		background-color: var(--background);
		padding: 0 0.25rem;
		font-size: 0.6875rem;
		line-height: 1.25rem;
		color: var(--muted-foreground);
		pointer-events: none;
		user-select: none;
	}
	.sidebar-search-empty {
		padding: 0.5rem 0.75rem;
		font-size: var(--text-xs);
		color: var(--muted-foreground);
	}
</style>
