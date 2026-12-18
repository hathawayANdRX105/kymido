<script lang="ts">
	// 别名页骨架：页头（搜索 + 创建）+ 别名卡片网格。
	import { SkeletonGrid, SkeletonHeader } from '$kit/skeleton/index.js'
</script>

<div class="page-skeleton-content space-y-4">
	<SkeletonHeader titleWidth="w-40" descriptionWidth="w-72" actions={2} />

	<SkeletonGrid cards={6} height="h-80" />
</div>