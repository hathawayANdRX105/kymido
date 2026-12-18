<script lang="ts">
	// IconRailDock：nav 面为当前面板时显示的 dock。
	//
	// 对齐桌面 IconRail：一个域一个图标。点域只改变侧栏列出的内容，刻意不路由、
	// 不关闭面板；真正跳页由侧栏里的条目负责（再点一次已列出的域会进入其根页，
	// 逻辑在 MobileStage）。
	import { DomainIcon } from '$ui/icon/index.js'
	import * as Dock from '$kit/dock/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { NavDomain } from '$router/nav.js'

	let {
		domains,
		activeDomainId,
		onSelect,
	}: {
		domains: NavDomain[]
		/** 侧栏当前列出的域（不一定等于路由所在域）。 */
		activeDomainId: string
		onSelect: (id: string) => void
	} = $props()

	const activeKey = $derived(activeDomainId ? `domain:${activeDomainId}` : null)
</script>

<Dock.Root label={t('rail.aria')} {activeKey}>
	<Dock.Group>
		{#each domains as domain (domain.id)}
			<Dock.Item
				dockKey={`domain:${domain.id}`}
				icon={domain.icon}
				iconComponent={DomainIcon}
				label={t(domain.labelKey)}
				active={domain.id === activeDomainId}
				onclick={() => onSelect(domain.id)}
				testid="dock-nav-domain"
			/>
		{/each}
	</Dock.Group>
</Dock.Root>
