<script lang="ts">
	// 统计页骨架：页头 + 用量图表卡片。
	import { Skeleton, SkeletonHeader } from '$kit/skeleton/index.js'
</script>

<div class="page-skeleton-content space-y-4">
	<SkeletonHeader titleWidth="w-40" descriptionWidth="w-72" actions={1} />

	<!-- 用量图表卡片：标题行 + 280px 图表区 -->
	<div class="panel-shadow rounded-xl border">
		<div class="flex items-center justify-between gap-3 border-b px-6 py-4">
			<Skeleton class="h-4 w-32" />
			<Skeleton class="h-7 w-40" />
		</div>
		<div class="p-6">
			<Skeleton class="h-[280px] w-full" />
		</div>
	</div>
</div>
