<script lang="ts">
	// MasonryItem — 标记组件，供 MasonryLayout 的子节点使用。自身不渲染盒子：
	// `display: contents` 保持被包裹卡片的类/样式不受影响，
	// 同时标记属性让 attachMasonry 能测量内部
	// 真实元素并驱动其行跨度。接收/转发全局
	// 属性（class、style、aria-*）到包裹元素上。
	import { ITEM_ATTRIBUTE } from './constants.js'
	import type { Snippet } from 'svelte'
	import type { HTMLAttributes } from 'svelte/elements'

	let { children, ...rest }: { children?: Snippet } & HTMLAttributes<HTMLElement> = $props()
</script>

<div {...{ [ITEM_ATTRIBUTE]: '' }} {...rest}>
	{@render children?.()}
</div>

<style>
	div {
		display: contents;
	}
</style>
