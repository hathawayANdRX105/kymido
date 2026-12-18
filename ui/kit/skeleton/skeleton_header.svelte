<script lang="ts">
	// 页面骨架页头：标题条 + 描述条 + 右侧操作条，与真实页面的 header 同构。
	import { Skeleton } from '$kit/skeleton/index.js'

	let {
		titleWidth = 'w-40',
		descriptionWidth = 'w-72',
		actions = 2,
	}: { titleWidth?: string; descriptionWidth?: string; actions?: number } = $props()
</script>

<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
	<div class="contents">
		<Skeleton class="order-1 h-8 {titleWidth}" />
		<Skeleton class="order-3 h-4 max-w-full {descriptionWidth}" />
	</div>
	<div class="order-2 flex items-center gap-2">
		{#each Array.from({ length: actions }, (_, index) => index) as action (action)}
			<Skeleton class={action === 0 ? 'h-8 w-56' : 'h-9 w-24'} />
		{/each}
	</div>
</div>
