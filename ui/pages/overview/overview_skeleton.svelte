<script lang="ts">
	// 总览页骨架：页头（标题 + 描述 + 日期/刷新）+ 四张指标卡 + 消耗趋势图表面板。
	import { Skeleton, SkeletonChart, SkeletonStats } from '$kit/skeleton/index.js'
</script>

<div class="page-skeleton-content space-y-4">
	<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
		<div class="contents">
			<Skeleton class="order-1 h-8 w-40" />
			<Skeleton class="order-3 h-4 w-72 max-w-full" />
		</div>
		<div class="order-2 flex items-center gap-2">
			<Skeleton class="h-3 w-28" />
			<Skeleton class="h-9 w-24" />
		</div>
	</div>
	<SkeletonStats cards={4} />
	<SkeletonChart />
</div>
