<script lang="ts">
	// MainDock：main pane 为当前面板时显示的 dock。
	//
	// dock 的业务半边：有哪些目的地、文案与跳转都归这里。胶囊、bump 与圆盘来自
	// `$kit/dock`，翻面手势属于 MobileStage。
	import { usePageActions } from './page_actions.svelte.js'
	import { t } from '$i18n/index.svelte.js'
	import { DomainIcon, Icon } from '$ui/icon/index.js'
	import { CatThemeIcon } from '$ui/icon/cat/index.js'
	import { Spinner } from '$ui/icon/animated/spinner/index.js'
	import * as DropdownMenu from '$kit/dropdown-menu/index.js'
	import * as Dock from '$kit/dock/index.js'
	import { themeState, toggleTheme } from '$theme/index.svelte.js'
	import type { NavDomain } from '$router/nav.js'

	let {
		domains,
		activeId,
		onSelect,
	}: {
		domains: NavDomain[]
		activeId: string
		onSelect: (id: string) => void
	} = $props()

	const pageActions = usePageActions()
	// 设置域在桌面由 rail 覆盖；带 `dockPlacement: 'center'` 的域占中央独立一格。
	const dockDomains = $derived(
		domains.filter((domain) => domain.showInDock !== false && domain.dockPlacement !== 'center'),
	)
	const centerDomain = $derived(domains.find((domain) => domain.dockPlacement === 'center'))
	const activeKey = $derived(
		centerDomain && activeId === centerDomain.id
			? `domain:${centerDomain.id}`
			: dockDomains.some((domain) => domain.id === activeId)
				? `domain:${activeId}`
				: null,
	)

</script>

<Dock.Root label={t('dock.aria')} {activeKey}>
	<Dock.Group>
		{#each dockDomains as domain (domain.id)}
			<Dock.Item
				dockKey={`domain:${domain.id}`}
				icon={domain.icon}
				iconComponent={DomainIcon}
				label={t(domain.labelKey)}
				active={domain.id === activeId}
				onclick={() => onSelect(domain.id)}
				testid="dock-domain"
			/>
		{/each}
	</Dock.Group>

	{#if centerDomain}
		<Dock.Center>
			<Dock.Item
				dockKey={`domain:${centerDomain.id}`}
				icon={centerDomain.icon}
				iconComponent={DomainIcon}
				label={t(centerDomain.labelKey)}
				iconSize={22}
				class="size-11"
				active={activeId === centerDomain.id}
				onclick={() => onSelect(centerDomain.id)}
				testid="dock-center-domain"
			/>
		</Dock.Center>
	{/if}

	<Dock.Group divider>
		<Dock.Slot dockKey="control:more">
			<DropdownMenu.Root>
				<DropdownMenu.Trigger
					class="dock-control"
					aria-label={t('dock.more')}
					data-testid="dock-more"
				>
					<Icon name="more-horizontal" size={18} />
				</DropdownMenu.Trigger>
				<DropdownMenu.Content side="top" align="end" sideOffset={10} class="w-56">
					{#if pageActions.list.length > 0}
						<DropdownMenu.Label>{t('dock.actions')}</DropdownMenu.Label>
						{#each pageActions.list as action (action.id)}
							<DropdownMenu.Item
								disabled={action.disabled || action.busy}
								onSelect={() => action.onSelect()}
								data-testid="dock-page-action"
							>
								{#if action.busy}
									<Spinner size={16} class="animate-spin" />
								{:else}
									<Icon name={action.icon} size={16} />
								{/if}
								{action.label}
							</DropdownMenu.Item>
						{/each}
						<DropdownMenu.Separator />
					{/if}
					<DropdownMenu.Item onSelect={toggleTheme}>
						<CatThemeIcon name={themeState.current === 'dark' ? 'sun' : 'moon'} size={16} />
						{t('sidebar.theme.toggle')}
					</DropdownMenu.Item>
				</DropdownMenu.Content>
			</DropdownMenu.Root>
		</Dock.Slot>
	</Dock.Group>
</Dock.Root>

<style>
	/* "更多"触发器的控件形状；正文滚动统一由纵向导航处理。 */
	/* "更多"触发器是 DropdownMenu.Trigger（子组件根元素），作用域选择器够不到，
	 * 因此这个类必须写成全局。 */
	:global(.dock-control) {
		display: inline-flex;
		width: 2.25rem;
		height: 2.25rem;
		align-items: center;
		justify-content: center;
		border-radius: 999px;
		color: var(--muted-foreground);
		outline: none;
		transition:
			background-color 150ms ease,
			color 150ms ease;
	}
	:global(.dock-control:hover) {
		background-color: var(--muted);
		color: var(--foreground);
	}
	:global(.dock-control:focus-visible) {
		box-shadow: 0 0 0 3px color-mix(in oklch, var(--ring) 50%, transparent);
	}
</style>
