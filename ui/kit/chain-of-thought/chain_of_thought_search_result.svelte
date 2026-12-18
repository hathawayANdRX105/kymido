<script lang="ts">
	// 单个搜索结果徽标。
	import type { Snippet } from 'svelte'
	import type { HTMLAttributes } from 'svelte/elements'
	import { cn } from '$helper/utils.js'
	import { Badge } from '$kit/badge/index.js'

	interface ChainOfThoughtSearchResultProps extends HTMLAttributes<HTMLElement> {
		children: Snippet
		class?: string
	}

	let { children, class: className, ...restProps }: ChainOfThoughtSearchResultProps = $props()
</script>

<Badge class={cn('gap-1 px-2 py-0.5 text-xs font-normal', className)} variant="secondary" {...restProps}>
	{@render children()}
</Badge>
