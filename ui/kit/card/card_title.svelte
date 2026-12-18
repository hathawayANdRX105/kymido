<script lang="ts">
	import type { HTMLAttributes } from "svelte/elements";
	import { cn, type WithElementRef } from "$helper/utils.js";
	import { getSkeletonLoading, Skeleton } from "$kit/skeleton/index.js";

	let {
		ref = $bindable(null),
		class: className,
		children,
		...restProps
	}: WithElementRef<HTMLAttributes<HTMLDivElement>> = $props();

	// 骨架作用域内加载时，标题换成一条短骨；宽度沿用标题自身的排布。
	const skeletonLoading = getSkeletonLoading();
	const loading = $derived(skeletonLoading());
</script>

<div
	bind:this={ref}
	data-slot="card-title"
	class={cn("leading-none font-semibold", className)}
	{...restProps}
>
	{#if loading}
		<Skeleton class="h-4 w-24 max-w-full" />
	{:else}
		{@render children?.()}
	{/if}
</div>
