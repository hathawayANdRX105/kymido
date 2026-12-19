<script lang="ts">
	// MainDock：main pane 为当前面板时显示的 dock。
	//
	// dock 的业务半边：有哪些目的地、文案与跳转都归这里。胶囊、bump 与圆盘来自
	// `$kit/dock`，翻面手势属于 MobileStage。
	import { t } from '$i18n/index.svelte.js'
	import { DomainIcon, Icon } from '$ui/icon/index.js'
	import * as Dock from '$kit/dock/index.js'
	import type { NavDomain } from '$router/nav.js'
	import { navMenu } from './nav_menu.svelte.js'

	let {
		domains,
		activeId,
		onSelect,
	}: {
		domains: NavDomain[]
		activeId: string
		onSelect: (id: string) => void
	} = $props()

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
			<button
				type="button"
				class="dock-control"
				aria-label={t('dock.more')}
				data-testid="dock-more"
				onclick={() => navMenu.show()}
			>
				<Icon name="more-horizontal" size={18} />
			</button>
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
