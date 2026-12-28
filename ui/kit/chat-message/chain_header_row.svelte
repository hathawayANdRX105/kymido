<script lang="ts">
	// 工作记录头部的一行：左侧 16px 图标槽 + 8px 间距 + 内容列，与 ChainOfThoughtStep
	// 的图标列/文字列共用同一条左对齐线（x=0 图标列，x=24 内容列）。
	// 没有图标时传 gutter 保留空槽，文字仍从内容列开始。
	import type { Snippet } from 'svelte'
	import type { HTMLAttributes } from 'svelte/elements'

	interface Props extends HTMLAttributes<HTMLDivElement> {
		leading?: Snippet
		gutter?: boolean
		trailing?: Snippet
		children?: Snippet
	}

	let { leading, gutter = false, trailing, children, ...restProps }: Props = $props()
</script>

<div class="flex min-w-0 items-center gap-2 leading-5" {...restProps}>
	{#if leading || gutter}
		<span class="flex w-4 shrink-0 items-center justify-center">
			{#if leading}
				{@render leading()}
			{/if}
		</span>
	{/if}
	<span class="flex min-w-0 flex-1 items-center gap-2">
		{@render children?.()}
	</span>
	{#if trailing}
		<span class="shrink-0">{@render trailing()}</span>
	{/if}
</div>
