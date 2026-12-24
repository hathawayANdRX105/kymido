<script lang="ts">
	// 导航抽屉：底部 sheet 汇总各域的页面、当前页面的动作与主题开关。
	import * as Drawer from '$kit/drawer/index.js'
	import { DRAWER_BOTTOM_HEIGHT } from '$kit/drawer/index.js'
	import { Icon, NavigationIcon } from '$ui/icon/index.js'
	import { CatThemeIcon } from '$ui/icon/cat/index.js'
	import { Spinner } from '$ui/icon/animated/spinner/index.js'
	import { navDomains } from '$app-nav'
	import { navItemLabel } from '$router/nav.js'
	import { t } from '$i18n/index.svelte.js'
	import { themeState, toggleTheme } from '$theme/index.svelte.js'
	import { usePageActions } from './page_actions.svelte.js'
	import { navMenu } from './nav_menu.svelte.js'
	import { presetsMenu } from '$ui/pages/presets/presets_menu.svelte.js'
	import PresetsDrawer from '$ui/pages/presets/presets_drawer.svelte'

	const actions = usePageActions()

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
		navMenu.open = false
		window.location.hash = `#${id}`
	}
</script>

<Drawer.Root bind:open={navMenu.open}>
	<Drawer.Content side="bottom" height={DRAWER_BOTTOM_HEIGHT} class="gap-0 p-0">
		<Drawer.Title class="sr-only">{t('dock.aria')}</Drawer.Title>
		<Drawer.Header title={t('dock.aria')} close={() => (navMenu.open = false)} />
		<div class="min-h-0 overflow-y-auto px-4 py-2">
			{#each groups as group (group.id)}
				<p class="nav-menu-group">{t(group.labelKey)}</p>
				<div class="nav-menu-grid">
					{#each group.items as item (item.id)}
						<button type="button" class="nav-menu-item" onclick={() => go(item.id)}>
							<NavigationIcon name={item.icon} size={16} />
							<span>{navItemLabel(item)}</span>
						</button>
					{/each}
				</div>
			{/each}

			{#if actions.list.length > 0}
				<p class="nav-menu-group">{t('dock.actions')}</p>
				<div class="nav-menu-grid">
					{#each actions.list as action (action.id)}
						<button
							type="button"
							class="nav-menu-item"
							disabled={action.disabled || action.busy}
							onclick={() => {
								navMenu.open = false
								action.onSelect()
							}}
						>
							{#if action.busy}
								<Spinner size={16} class="animate-spin" />
							{:else}
								<Icon name={action.icon} size={16} />
							{/if}
							<span>{action.label}</span>
						</button>
					{/each}
				</div>
			{/if}

			<p class="nav-menu-group">{t('relay.nav.group.presets')}</p>
			<div class="nav-menu-grid">
				<button
					type="button"
					class="nav-menu-item"
					data-testid="nav-presets"
					onclick={() => {
						navMenu.open = false
						presetsMenu.show()
					}}
				>
					<NavigationIcon name="settings" size={16} />
					<span>{t('relay.presets.title')}</span>
				</button>
			</div>

			<p class="nav-menu-group">{t('relay.nav.group.settings')}</p>
			<div class="nav-menu-grid">
				<button type="button" class="nav-menu-item" onclick={toggleTheme}>
					<CatThemeIcon name={themeState.current === 'dark' ? 'sun' : 'moon'} size={16} />
					<span>{t('sidebar.theme.toggle')}</span>
				</button>
			</div>
		</div>
	</Drawer.Content>
</Drawer.Root>

<!-- 预设抽屉：独立业务，从导航菜单打开；与模型配置抽屉互不相干。 -->
<PresetsDrawer />

<style>
	.nav-menu-group {
		margin: 0.75rem 0 0.375rem;
		font-size: 0.62rem;
		letter-spacing: 0.08em;
		text-transform: uppercase;
		color: var(--muted-foreground);
	}
	.nav-menu-grid {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
	}
	.nav-menu-item {
		display: inline-flex;
		align-items: center;
		gap: 4px;
		border: 1px solid var(--border);
		border-radius: calc(var(--radius) - 2px);
		padding: 4px;
		font-size: 0.72rem;
		color: var(--foreground);
	}
	.nav-menu-item:hover {
		background-color: var(--muted);
	}
	.nav-menu-item:disabled {
		opacity: 0.5;
	}
</style>
