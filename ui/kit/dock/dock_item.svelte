<script lang="ts">
	// Dock.Item：dock 上的一个图标按钮。自己登记尺寸，并在悬停/聚焦时驱动共享
	// 的 bump；激活圆盘由根节点负责。
	import type { Component } from 'svelte'
	import { Icon } from '$ui/icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { cn } from '$helper/utils.js'
	import { useDock } from './dock_state.svelte.js'

	let {
		dockKey,
		icon,
		iconComponent,
		label,
		onclick,
		active = false,
		disabled = false,
		testid,
		iconSize = 18,
		class: className,
	}: {
		/** 稳定标识，用于测量与激活标记。 */
		dockKey: string
		icon: string
		iconComponent?: Component<{ name: string; size?: number; class?: string; style?: string }>
		/** 无障碍名称与悬浮提示。 */
		label: string
		onclick?: () => void
		/** 根节点的 `activeKey` 指向本项。 */
		active?: boolean
		disabled?: boolean
		testid?: string
		iconSize?: number
		class?: string
	} = $props()

	const dock = useDock()
	let element = $state<HTMLElement | null>(null)

	$effect(() => {
		const node = element
		if (!node) return
		dock.register(dockKey, node)
		return () => dock.unregister(dockKey)
	})

	const focused = $derived(dock.focusKey === dockKey)
</script>

<IconButton
	size="sm"
	class={cn(
		// 36px 点击区是 dock 的形状约定，不由调用方决定；中间位用自己的尺寸类覆盖。
		'dock-item size-9',
		active && 'dock-item-active',
		className,
	)}
	bind:ref={element}
	{disabled}
	onclick={onclick}
	onpointerenter={(event) => {
		// 只有鼠标配谈「悬停」：触屏一次点按也会留下持久的 hover，凸起与放大
		// 于是停在被点项上，胶囊轮廓与图标都不再归中。
		if (event.pointerType === 'mouse') dock.focus(dockKey)
	}}
	onmouseleave={() => {
		// 焦点仍在按钮上时不清空，否则键盘用户会看到 bump 与放大消失。
		if (document.activeElement !== element) dock.blur()
	}}
	onfocus={() => {
		// 键盘焦点才驱动 bump：触屏点按会把焦点留在按钮上，直接 focus 会让凸起
		// 与放大永久停在该项，胶囊轮廓随之倾斜。指针点按不匹配 :focus-visible。
		if (document.activeElement?.matches(':focus-visible')) dock.focus(dockKey)
	}}
	onblur={() => dock.blur()}
	aria-label={label}
	title={label}
	data-dock-key={dockKey}
	data-testid={testid}
>
	<Icon
		name={icon}
		size={iconSize}
		renderer={iconComponent}
		class={cn('origin-center transition-transform duration-300 ease-out', focused && 'scale-125')}
		style="width: {iconSize / 16}rem; height: {iconSize / 16}rem"
	/>
</IconButton>

<style>
	/* 这些类落在 IconButton 的根元素上，只能写成全局选择器。 */
	:global(.dock-item) {
		border-radius: 999px;
		color: var(--muted-foreground);
	}
	/* 激活项背后的圆盘把图标反色。 */
	:global(.dock-item-active) {
		color: var(--background);
	}
	:global(.dock-item-active:hover) {
		background-color: transparent;
		color: var(--background);
	}
</style>
