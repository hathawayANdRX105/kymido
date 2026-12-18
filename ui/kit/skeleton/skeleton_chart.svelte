<script lang="ts">
	// 图表面板骨架：标题行（标题 + 副标 + 右侧分段按钮）+ 柱状图区域。
	import { Skeleton } from '$kit/skeleton/index.js'

	let {
		height = 'h-[320px]',
		segments = 3,
	}: { height?: string; segments?: number } = $props()

	// 固定的柱高序列：看起来像一张图表，且每次渲染一致。
	const bars = [38, 62, 30, 76, 52, 68, 44, 88, 58, 72, 48, 82, 36, 64, 54, 70]
</script>

<div class="panel-shadow rounded-xl border">
	<div class="flex flex-wrap items-center justify-between gap-3 px-6 py-4">
		<div class="flex flex-col gap-2">
			<Skeleton class="h-4 w-24" />
			<Skeleton class="h-3 w-32" />
		</div>
		<div class="flex items-center gap-2">
			{#each Array.from({ length: segments }, (_, index) => index) as segment (segment)}
				<Skeleton class="h-7 w-16" />
			{/each}
		</div>
	</div>
	<div class="px-6 pb-6">
		<div class="{height} flex items-end gap-2 border-b border-l border-line-layout/40 px-2 pt-2">
			{#each bars as barHeight, index (index)}
				<Skeleton class="flex-1 rounded-t-sm" style={`height: ${barHeight}%`} />
			{/each}
		</div>
	</div>
</div>
