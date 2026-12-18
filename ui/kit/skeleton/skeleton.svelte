<script lang="ts">
	// 基础骨条：一个带脉冲动画的圆角占位块。所有骨架骨件都由它拼出，
	// 颜色走 --muted token，白天/黑夜预设自动翻转。
	import { cn, type WithElementRef, type WithoutChildren } from "$helper/utils.js";
	import type { HTMLAttributes } from "svelte/elements";

	let {
		ref = $bindable(null),
		class: className,
		...restProps
	}: WithoutChildren<WithElementRef<HTMLAttributes<HTMLDivElement>>> = $props();
</script>

<div
	bind:this={ref}
	data-slot="skeleton"
	class={cn("bg-muted rounded-md animate-pulse", className)}
	{...restProps}
></div>
