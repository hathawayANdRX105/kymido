<script lang="ts">
	// 搜索结果行：横向排列若干结果徽标。
	import type { Snippet } from 'svelte'
	import type { HTMLAttributes } from 'svelte/elements'
	import { cn } from '$helper/utils.js'

	interface ChainOfThoughtSearchResultsProps extends HTMLAttributes<HTMLDivElement> {
		children: Snippet
		class?: string
	}

	let { children, class: className, ...restProps }: ChainOfThoughtSearchResultsProps = $props()
</script>

<div class={cn('flex items-center gap-2', className)} {...restProps}>
	{@render children()}
</div>
