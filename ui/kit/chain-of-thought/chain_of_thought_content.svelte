<script lang="ts">
	// 思考链内容区：展开即挂载（不做高度滑入动画——列表长时逐帧量高很慢）。
	import type { Snippet } from 'svelte'
	import { cn } from '$helper/utils.js'
	import { getChainOfThoughtContext } from './chain_of_thought_context.svelte.js'

	interface ChainOfThoughtContentProps {
		children: Snippet
		class?: string
	}

	let { children, class: className }: ChainOfThoughtContentProps = $props()
	const context = getChainOfThoughtContext()
</script>

{#if context.isOpen}
	<div class={cn('mt-2 space-y-3 pl-2 text-popover-foreground', className)}>
		{@render children()}
	</div>
{/if}
