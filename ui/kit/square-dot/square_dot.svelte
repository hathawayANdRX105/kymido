<script lang="ts">
	// 方形标记：用于标签与图例，不改动既有圆形 StatusDot 的语义。
	import { cn } from '$helper/utils.js'
	import type { HTMLAttributes } from 'svelte/elements'

	let {
		class: className,
		...rest
	}: HTMLAttributes<HTMLSpanElement> = $props()
</script>

<span data-slot="square-dot" aria-hidden="true" class={cn('inline-block size-1.5 shrink-0 rounded-[2px]', className)} {...rest}></span>
