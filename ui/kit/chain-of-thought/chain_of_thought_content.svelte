<script lang="ts">
	// 思考链内容区：折叠/展开用 grid 行高过渡（与侧栏分组折叠同款动画：0fr ↔ 1fr，250ms ease-out）。
	// 首次展开才挂载内容（列表可能很长），之后常驻 DOM 以支持收起动画；收起时 inert + overflow-hidden。
	import type { Snippet } from 'svelte'
	import { cn } from '$helper/utils.js'
	import { getChainOfThoughtContext } from './chain_of_thought_context.svelte.js'

	interface ChainOfThoughtContentProps {
		children: Snippet
		class?: string
	}

	let { children, class: className }: ChainOfThoughtContentProps = $props()
	const context = getChainOfThoughtContext()

	let kept = $state(false)
	$effect.pre(() => {
		if (context.isOpen) kept = true
	})
</script>

<div
	class={cn('grid transition-[grid-template-rows] duration-250 ease-out', className)}
	style:grid-template-rows={context.isOpen ? '1fr' : '0fr'}
	inert={!context.isOpen}
>
	<div class="min-h-0 overflow-hidden">
		{#if kept}
			<div class="mt-2 space-y-3 pl-2 text-popover-foreground">
				{@render children()}
			</div>
		{/if}
	</div>
</div>
