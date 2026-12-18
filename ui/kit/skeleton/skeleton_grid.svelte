<script lang="ts">
	// 卡片网格骨架：masonry/网格页面用，卡片数与高度可调。
	import { Skeleton } from '$kit/skeleton/index.js'

	let {
		cards = 9,
		height = 'h-64',
		columns = '[grid-template-columns:repeat(auto-fill,minmax(280px,1fr))]',
	}: { cards?: number; height?: string; columns?: string } = $props()
</script>

<div class="grid gap-3 {columns}">
	{#each Array.from({ length: cards }, (_, index) => index) as card (card)}
		<Skeleton class="{height} w-full rounded-xl" />
	{/each}
</div>
