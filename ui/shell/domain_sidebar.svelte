<script lang="ts">
	// DomainSidebar —— 侧边栏内容的分发点。
	// 普通 domain 渲染页面列表；带 `sidebar` 加载器的 domain（harness）
	// 渲染自己的会话树。外壳只负责布局，不认识具体页面。
	import SidebarNav from './sidebar_nav.svelte'
	import type { NavDomain } from '$router/nav.js'

	let {
		domain,
		activeItemId,
		onNavigate,
		onOpenRequest = null,
		showShortcutHint = true,
		searchable = true,
	}: {
		domain: NavDomain | undefined
		activeItemId: string
		onNavigate: (id: string) => void
		onOpenRequest?: (() => void) | null
		showShortcutHint?: boolean
		searchable?: boolean
	} = $props()
</script>

{#if domain?.sidebar}
	{#await domain.sidebar() then mod}
		{@const DomainSidebarContent = mod.default}
		<DomainSidebarContent {onNavigate} {onOpenRequest} {showShortcutHint} />
	{:catch}
		<SidebarNav
			sections={domain.sections}
			{activeItemId}
			{onNavigate}
			{onOpenRequest}
			{showShortcutHint}
			{searchable}
		/>
	{/await}
{:else}
	<SidebarNav
		sections={domain?.sections ?? []}
		{activeItemId}
		{onNavigate}
		{onOpenRequest}
		{showShortcutHint}
		{searchable}
	/>
{/if}
