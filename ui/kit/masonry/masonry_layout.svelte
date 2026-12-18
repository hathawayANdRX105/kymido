<script lang="ts">
	// MasonryLayout — 以单位行为瀑布流引擎的 CSS grid。子组件
	// 无需声明任何东西；attach 模块读取每个 MasonryItem 的内容
	// 高度并将其跨越到单位行上，因此卡片内部保持不动
	// （列宽统一、高度跟随内容）。改编自
	// @masonry-grid（TrigenSoftware）：使用内容高度跨度而非其
	// 基于 transform 的宽高比引擎，使用 Svelte 5 {@attach} 而非
	// 其旧式 `use:` action。
	import { ROW_UNIT } from './constants.js'
	import { attachMasonry } from './masonry_attach.svelte.js'
	import type { Snippet } from 'svelte'

	let {
		/** 最小列宽（px）；列数由浏览器决定。 */
		minColumnWidth = 280,
		/** 最大列数；省略时完全由最小列宽与容器宽度决定。 */
		maxColumns,
		/** 列/行之间的间距（px）。 */
		gap = 12,
		class: className,
		children,
	}: {
		minColumnWidth?: number
		gap?: number
		maxColumns?: number
		class?: string
		children: Snippet
	} = $props()

	const masonry = attachMasonry()

	$effect(() => {
		// 读取 props 即完成注册：布局 prop 变化会重新测量，
		// 观察器 tick 同样会触发。measure() 写入 DOM 跨度（外部
		// 系统同步），而非组件状态，因此用 effect 才合适。
		void minColumnWidth
		void gap
		masonry.tick
		masonry.measure()
	})
	// 上限通过抬高最小列宽实现，仍保留 auto-fill 对容器宽度的响应。
	const minTrack = $derived(
		maxColumns
			? `max(${minColumnWidth}px, calc((100% - ${(maxColumns - 1) * gap}px) / ${maxColumns}))`
			: `${minColumnWidth}px`,
	)
</script>

<div
	{@attach masonry.attach}
	class={className}
	style="--masonry-gap: {gap}px; grid-auto-rows: {ROW_UNIT}px; grid-template-columns: repeat(auto-fill, minmax({minTrack}, 1fr));"
>
	{@render children()}
</div>

<style>
	div {
		display: grid;
		gap: var(--masonry-gap);
		/* 条目保持其内容的自然高度（不拉伸）：跨度计算
		 * 测量卡片盒子，内容收缩会再次触发观察器。 */
		align-items: start;
		grid-auto-flow: row;
	}
</style>
