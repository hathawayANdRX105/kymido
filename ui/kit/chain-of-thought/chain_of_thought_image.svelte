<script lang="ts">
	// 思考链里的图片块：可选说明文字。
	import type { Snippet } from 'svelte'
	import type { HTMLAttributes } from 'svelte/elements'
	import { cn } from '$helper/utils.js'

	interface ChainOfThoughtImageProps extends HTMLAttributes<HTMLDivElement> {
		caption?: string
		children: Snippet
		class?: string
	}

	let { caption, children, class: className, ...restProps }: ChainOfThoughtImageProps = $props()
</script>

<div class={cn('mt-2 space-y-2', className)} {...restProps}>
	<div class="bg-muted relative flex max-h-[22rem] items-center justify-center overflow-hidden rounded-lg p-3">
		{@render children()}
	</div>
	{#if caption}
		<p class="text-muted-foreground text-xs">{caption}</p>
	{/if}
</div>
