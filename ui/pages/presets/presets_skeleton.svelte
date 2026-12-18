<script lang="ts">
	// 预设页骨架：页头 + 预设卡片网格。
	import { Skeleton, SkeletonGrid, SkeletonHeader } from '$kit/skeleton/index.js'
</script>

<div class="page-skeleton-content space-y-4">
	<SkeletonHeader titleWidth="w-32" descriptionWidth="w-72" actions={1} />

	<SkeletonGrid cards={4} height="h-40" />
</div>
