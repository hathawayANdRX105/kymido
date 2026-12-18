<script lang="ts">
	// 面板骨架：带边框的卡片，含一处标题行与若干内容行；行内可放列条。
	import { Skeleton } from '$kit/skeleton/index.js'

	let {
		titleWidth = 'w-32',
		rows = 6,
		columns = 0,
		rowHeight = 'h-4',
		showHeaderBorder = true,
	}: {
		titleWidth?: string
		rows?: number
		/** 大于 0 时每行按列渲染多条，模拟表格。 */
		columns?: number
		rowHeight?: string
		showHeaderBorder?: boolean
	} = $props()

	const rowList = $derived(Array.from({ length: Math.max(1, rows) }, (_, index) => index))
	const columnList = $derived(Array.from({ length: Math.max(1, columns) }, (_, index) => index))
</script>

<div class="panel-shadow rounded-xl border">
	<div class="flex items-center justify-between gap-3 px-6 py-4 {showHeaderBorder ? 'border-b' : ''}">
		<Skeleton class="h-4 {titleWidth}" />
		<Skeleton class="h-7 w-40" />
	</div>
	{#each rowList as row (row)}
		<div class="flex items-center gap-4 border-b px-6 py-3 last:border-b-0">
			{#if columns > 0}
				{#each columnList as column (column)}
					<Skeleton class="{rowHeight} flex-1" />
				{/each}
			{:else}
				<Skeleton class="{rowHeight} flex-1" />
			{/if}
		</div>
	{/each}
</div>
