<script lang="ts">
	// Dock.Group：一行横向排列的子项。只做布局，表面与标记仍归 dock 根节点。
	import { cn } from '$helper/utils.js'
	import type { Snippet } from 'svelte'

	let {
		divider = false,
		class: className,
		children,
	}: {
		/** 在本组前缘画一条控件分隔线。 */
		divider?: boolean
		class?: string
		children: Snippet
	} = $props()
</script>

<div class={cn('dock-group', divider && 'dock-group-divider', className)}>
	{@render children()}
</div>

<style>
	.dock-group {
		position: relative;
		z-index: 1;
		display: flex;
		align-items: center;
		gap: 0.0625rem;
	}
	/* 分隔线落在 flex gap 内，不占宽度，bump 仍按实测的项中心对齐。 */
	.dock-group-divider::before {
		content: '';
		position: absolute;
		top: 50%;
		left: -0.125rem;
		width: 1px;
		height: 1.25rem;
		transform: translateY(-50%);
		background-color: var(--border);
	}
</style>