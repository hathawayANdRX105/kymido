<script lang="ts">
	// 方阵点阵：5×5 点，对角线扫过，用于页面/导航加载。
	// progress 由调用方驱动（0..1），这样它能和加载胶囊共用同一套动效生命周期；
	// static 时退化成低亮度静态点阵（reduced-motion）。
	import { cn } from '$helper/utils.js'

	let {
		progress = 0,
		static: isStatic = false,
		size = 20,
		class: className,
	}: { progress?: number; static?: boolean; size?: number; class?: string } = $props()

	const GRID = 5
	const dots = Array.from({ length: GRID * GRID }, (_, index) => {
		const row = Math.floor(index / GRID)
		const column = index % GRID
		const diagonal = row + (GRID - 1 - column)
		const parity = (row + column) % 2
		return { index, row, column, delay: (diagonal / 8) * 0.2 + parity * 0.5 }
	})

	/// 单个点的透明度：快速亮起，再缓慢衰减，按对角线顺序错开。
	function dotOpacity(current: number, delay: number): number {
		const phase = (current - delay + 1) % 1
		if (phase < 0.14) return 0.08 + (0.92 * phase) / 0.14
		if (phase < 0.3) return 1 - (0.88 * (phase - 0.14)) / 0.16
		return 0.12 - (0.04 * (phase - 0.3)) / 0.7
	}
</script>

<svg
	class={cn('block flex-none', className)}
	viewBox="0 0 20 20"
	width={size}
	height={size}
	aria-hidden="true"
>
	{#each dots as dot (dot.index)}
		<circle
			cx={2.5 + dot.column * 4}
			cy={2.5 + dot.row * 4}
			r="1.2"
			fill="currentColor"
			style:opacity={isStatic ? 0.22 : dotOpacity(progress, dot.delay)}
		></circle>
	{/each}
</svg>
