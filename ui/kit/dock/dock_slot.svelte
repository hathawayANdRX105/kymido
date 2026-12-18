<script lang="ts">
	// Dock.Slot：给"不是普通图标按钮"的控件（下拉触发器、分段控件等）用的
	// 无样式测量容器。槽负责把悬停/聚焦转给共享 bump，外观由子元素自己决定。
	import { cn } from '$helper/utils.js'
	import { useDock } from './dock_state.svelte.js'
	import type { Snippet } from 'svelte'

	let {
		dockKey,
		class: className,
		children,
	}: {
		dockKey: string
		class?: string
		children: Snippet
	} = $props()

	const dock = useDock()
	let element = $state<HTMLElement | null>(null)

	$effect(() => {
		const node = element
		if (!node) return
		dock.register(dockKey, node)
		return () => dock.unregister(dockKey)
	})
</script>

<div
	class={cn('dock-slot', className)}
	role="presentation"
	bind:this={element}
	data-dock-key={dockKey}
	onpointerenter={(event) => {
		// 同 Dock.Item：触屏点按留下的持久 hover 会让凸起停在错误的位置。
		if (event.pointerType === 'mouse') dock.focus(dockKey)
	}}
	onmouseleave={() => {
		// 槽内仍有焦点时不清空，避免与键盘焦点互相覆盖。
		if (!element?.contains(document.activeElement)) dock.blur()
	}}
	onfocusin={() => {
		// 同 Dock.Item：只有键盘导航造成的焦点才驱动凸起。
		if (document.activeElement?.matches(':focus-visible')) dock.focus(dockKey)
	}}
	onfocusout={() => {
		if (!element?.contains(document.activeElement)) dock.blur()
	}}
>
	{@render children()}
</div>

<style>
	.dock-slot {
		position: relative;
		display: flex;
		align-items: center;
		justify-content: center;
	}
</style>