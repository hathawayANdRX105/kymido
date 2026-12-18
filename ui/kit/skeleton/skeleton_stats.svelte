<script lang="ts">
	// 指标卡行骨架：按 MetricCard 的内部结构出骨（标签、数值、徽章、底部两行），
	// 而不是一整块灰块。数量与高度由调用方决定。
	import { Skeleton } from '$kit/skeleton/index.js'

	let {
		cards = 4,
		columns = 'sm:grid-cols-2 xl:grid-cols-4',
		height = '',
	}: { cards?: number; columns?: string; height?: string } = $props()
</script>

<div class="grid gap-3 {columns}">
	{#each Array.from({ length: cards }, (_, index) => index) as card (card)}
		<div class="panel-shadow flex flex-col gap-3 rounded-xl border bg-card p-4 {height}">
			<div class="flex items-start justify-between gap-2">
				<Skeleton class="h-3 w-14" />
				<Skeleton class="h-5 w-12 rounded-full" />
			</div>
			<Skeleton class="h-7 w-24" />
			<div class="flex flex-col gap-1.5">
				<Skeleton class="h-3.5 w-32 max-w-full" />
				<Skeleton class="h-3 w-24 max-w-full" />
			</div>
		</div>
	{/each}
</div>
