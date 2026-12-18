<script lang="ts">
	import { cn, type WithElementRef } from "$helper/utils.js";
	import type { HTMLAttributes } from "svelte/elements";
	import { getSkeletonLoading, Skeleton } from "$kit/skeleton/index.js";

	let {
		ref = $bindable(null),
		class: className,
		/** 骨架行数/每行列数：加载时按表格结构渲染占位行。 */
		rows = 6,
		columns = 5,
		children,
		...restProps
	}: WithElementRef<HTMLAttributes<HTMLTableSectionElement>> & {
		rows?: number;
		columns?: number;
	} = $props();

	const skeletonLoading = getSkeletonLoading();
	const loading = $derived(skeletonLoading());
	const rowList = $derived(Array.from({ length: Math.max(1, rows) }, (_, index) => index));
	const columnList = $derived(Array.from({ length: Math.max(1, columns) }, (_, index) => index));
</script>

<tbody
	bind:this={ref}
	data-slot="table-body"
	class={cn("[&_tr:last-child]:border-0", className)}
	{...restProps}
>
	{#if loading}
		{#each rowList as row (row)}
			<tr class="border-b border-input/60">
				{#each columnList as column (column)}
					<td class="px-2 py-3 align-middle">
						<Skeleton class="h-4 w-full" />
					</td>
				{/each}
			</tr>
		{/each}
	{:else}
		{@render children?.()}
	{/if}
</tbody>
