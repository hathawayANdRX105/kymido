<script lang="ts">
	import type { HTMLAttributes } from "svelte/elements";
	import { cn, type WithElementRef } from "$helper/utils.js";
	import { getSkeletonLoading, Skeleton } from "$kit/skeleton/index.js";

	let {
		ref = $bindable(null),
		class: className,
		children,
		...restProps
	}: WithElementRef<HTMLAttributes<HTMLParagraphElement>> = $props();

	const skeletonLoading = getSkeletonLoading();
	const loading = $derived(skeletonLoading());
</script>

<p
	bind:this={ref}
	data-slot="card-description"
	class={cn("text-muted-foreground text-sm", className)}
	{...restProps}
>
	{#if loading}
		<Skeleton class="h-3 w-40 max-w-full" />
	{:else}
		{@render children?.()}
	{/if}
</p>
