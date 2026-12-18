<script lang="ts">
	// 思考链内容区：展开时用 Svelte motion 平滑滑入。
	import type { Snippet } from 'svelte'
	import { cubicOut } from 'svelte/easing'
	import { slide } from 'svelte/transition'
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
	<div
		class={cn('mt-2 space-y-3 pl-2 text-popover-foreground', className)}
		transition:slide={{ duration: 250, easing: cubicOut }}
	>
		{@render children()}
	</div>
{/if}
