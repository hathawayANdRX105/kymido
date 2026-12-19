<script lang="ts">
	// 输入框上方的导航入口：底部抽屉汇总各域的页面。
	import * as Sheet from '$kit/sheet/index.js'
	import { NavigationIcon } from '$ui/icon/index.js'
	import { navDomains } from '$app-nav'
	import { navItemLabel } from '$router/nav.js'
	import { t } from '$i18n/index.svelte.js'

	let open = $state(false)

	/** 与侧栏菜单同源：所有非 Harness 域的页面。 */
	const groups = $derived(
		navDomains(true)
			.filter((domain) => domain.id !== 'harness' && !domain.utility)
			.map((domain) => ({
				id: domain.id,
				labelKey: domain.labelKey,
				items: domain.sections.flatMap((section) => section.items),
			}))
			.filter((group) => group.items.length > 0),
	)

	function go(id: string): void {
		open = false
		window.location.hash = `#${id}`
	}
</script>

<button
	type="button"
	class="nav-menu-trigger"
	onclick={() => (open = true)}
	aria-label={t('dock.aria')}
>
	<NavigationIcon name="layout-grid" size={15} />
	<span>{t('relay.nav.group.settings')}</span>
</button>

<Sheet.Root bind:open>
	<Sheet.Content side="bottom" class="max-h-[70dvh] gap-0 p-0">
		<Sheet.Header class="border-b px-4 py-3">
			<Sheet.Title class="text-sm font-medium">{t('relay.nav.group.settings')}</Sheet.Title>
		</Sheet.Header>
		<div class="min-h-0 overflow-y-auto px-3 py-3">
			{#each groups as group (group.id)}
				<p class="nav-menu-group">{t(group.labelKey)}</p>
				{#each group.items as item (item.id)}
					<button type="button" class="nav-menu-item" onclick={() => go(item.id)}>
						<NavigationIcon name={item.icon} size={16} />
						<span class="truncate">{navItemLabel(item)}</span>
					</button>
				{/each}
			{/each}
		</div>
	</Sheet.Content>
</Sheet.Root>

<style>
	.nav-menu-trigger {
		display: inline-flex;
		height: 1.75rem;
		align-items: center;
		gap: 0.375rem;
		border: 1px solid var(--border);
		border-radius: 999px;
		padding: 0 0.625rem;
		font-size: 0.7rem;
		color: var(--muted-foreground);
	}
	.nav-menu-trigger:hover {
		background-color: var(--muted);
		color: var(--foreground);
	}
	.nav-menu-group {
		margin: 0.5rem 0 0.25rem;
		padding: 0 0.5rem;
		font-size: 0.62rem;
		letter-spacing: 0.08em;
		text-transform: uppercase;
		color: var(--muted-foreground);
	}
	.nav-menu-item {
		display: flex;
		width: 100%;
		height: 2.25rem;
		align-items: center;
		gap: 0.5rem;
		border-radius: calc(var(--radius) - 2px);
		padding: 0 0.5rem;
		font-size: 0.8rem;
		color: var(--foreground);
	}
	.nav-menu-item:hover {
		background-color: var(--muted);
	}
</style>
