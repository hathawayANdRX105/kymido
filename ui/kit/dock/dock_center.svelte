<script lang="ts">
	// Dock.Center：dock 中间抬起的槽位（应用入口、主操作等）。只负责位置，
	// 外观由其中的子项决定。
	import { cn } from '$helper/utils.js'
	import type { Snippet } from 'svelte'

	let { class: className, children }: { class?: string; children: Snippet } = $props()
</script>

<div class={cn('dock-center', className)}>
	{@render children()}
</div>

<style>
	.dock-center {
		position: relative;
		z-index: 1;
		display: flex;
		align-items: center;
		gap: 0.0625rem;
	}
</style>