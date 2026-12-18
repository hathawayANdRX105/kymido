<script lang="ts">
	import { cn, type WithElementRef } from "$helper/utils.js";
	import type { HTMLThAttributes } from "svelte/elements";
	import { getSkeletonLoading, Skeleton } from "$kit/skeleton/index.js";

	let {
		ref = $bindable(null),
		class: className,
		children,
		...restProps
	}: WithElementRef<HTMLThAttributes> = $props();

	const skeletonLoading = getSkeletonLoading();
	const loading = $derived(skeletonLoading());
</script>

<th
	bind:this={ref}
	data-slot="table-head"
	class={cn(
		"text-foreground h-10 bg-clip-padding px-2 text-start align-middle font-medium whitespace-nowrap [&:has([role=checkbox])]:pe-0",
		className
	)}
	{...restProps}
>
	{#if loading}
		<Skeleton class="h-3 w-16" />
	{:else}
		{@render children?.()}
	{/if}
</th>
