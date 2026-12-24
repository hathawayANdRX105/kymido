<script lang="ts" module>
	export type DrawerHeaderTab<T = string> = {
		/** 稳定 id；`activeId` 与 `onselect` 都用它。 */
		id: T
		/** 已本地化的标签。 */
		label: string
	}
</script>

<script lang="ts" generics="T extends string = string">
	// DrawerHeader —— 下拉抽屉的复用头：小白条把手 + 其上间距 + tab 行 + 右侧动作区。
	// 刻意不带标题与关闭按钮：sr-only 标题由调用方用 Sheet.Title 提供。
	// 传 `close` 时头部自渲染小白条（下拉超过阈值调用 close），调用方应在
	// Sheet.Content 上传 `grabber={false}` 关掉 kit 默认把手，避免重复。
	// tab 超宽时横向滚动，不换行不挤压动作区。
	import type { Snippet } from 'svelte'
	import { t } from '$i18n/index.svelte.js'

	let {
		tabs,
		activeId,
		onselect,
		ariaLabel,
		actions,
		close,
	}: {
		tabs: readonly DrawerHeaderTab<T>[]
		/** 当前激活 tab 的 id。 */
		activeId: T
		/** 点 tab 回传其 id。 */
		onselect: (id: T) => void
		/** tablist 的 aria-label（抽屉用途名）。 */
		ariaLabel?: string
		/** 右侧动作区（按钮组），每个抽屉自带；不传则不渲染。 */
		actions?: Snippet
		/** 传入后渲染小白条把手：跟随下拉位移，超过阈值调用（抽屉收起）。 */
		close?: () => void
	} = $props()
</script>

<div
	class="relative grid h-12 shrink-0 grid-cols-[minmax(0,1fr)_auto] items-end gap-1 border-b border-border/70 px-2 pb-1 pt-2"
>
	{#if close}
		<!-- 把手可下拉关闭：无关闭钮的纯触屏场景靠它关抽屉；阈值一半即收。 -->
		<div
			class="absolute top-0 left-0 flex h-6 w-full touch-none items-start justify-center pt-2"
			role="button"
			tabindex="-1"
			aria-label={t('common.close')}
			onpointerdown={(event) => {
				const bar = event.currentTarget
				const startY = event.clientY
				let lastY = startY
				const onMove = (move: PointerEvent) => {
					lastY = move.clientY
					bar.style.transform = `translateY(${Math.max(0, lastY - startY)}px)`
				}
				const onUp = () => {
					window.removeEventListener('pointermove', onMove)
					window.removeEventListener('pointerup', onUp)
					if (lastY - startY > 40) close()
					bar.style.transform = ''
				}
				window.addEventListener('pointermove', onMove)
				window.addEventListener('pointerup', onUp)
			}}
		>
			<div class="h-1 w-10 rounded-full bg-muted-foreground/40"></div>
		</div>
	{/if}
	<div class="drawer-tabs flex min-w-0 items-end gap-1 overflow-x-auto" role="tablist" aria-label={ariaLabel}>
		{#each tabs as tab (tab.id)}
			<button
				type="button"
				role="tab"
				aria-selected={activeId === tab.id}
				class="h-7 shrink-0 rounded-md px-3 text-xs font-medium transition-colors {activeId === tab.id
					? 'bg-muted text-foreground'
					: 'text-muted-foreground hover:text-foreground'}"
				onclick={() => onselect(tab.id)}
			>
				{tab.label}
			</button>
		{/each}
	</div>
	{#if actions}
		<div class="flex shrink-0 items-center gap-1">
			{@render actions()}
		</div>
	{/if}
</div>

<style>
	/* tab 超宽时横向滚动，但不露出滚动条：滚动暗示由截断的 tab 本身给出。 */
	.drawer-tabs {
		scrollbar-width: none;
	}
	.drawer-tabs::-webkit-scrollbar {
		display: none;
	}
</style>
