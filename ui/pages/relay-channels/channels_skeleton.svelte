<script lang="ts">
	// 渠道页骨架：页头 + 卡片网格（末几张小屏隐藏）。
	import { SkeletonGrid, SkeletonHeader } from '$kit/skeleton/index.js'
</script>

<div class="page-skeleton-content space-y-4">
	<SkeletonHeader titleWidth="w-44" descriptionWidth="w-72" />
	<SkeletonGrid cards={9} height="h-64" />
</div>
