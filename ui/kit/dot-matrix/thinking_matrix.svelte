<script lang="ts">
	// 思考链头部的六边形点阵指示器：3-5-7-7-7-5-3 的菱形网格。
	// 四种运行状态各有一份独立的动画（均取自 sv-matrix hex 家族，按菱形网格改写）：
	//   running  — 三臂旋转扫光（hex-2 三辐条：三折旋转对称的旋转光束）
	//   thinking — 双臂螺旋（hex-5 螺旋波：两条臂从中心向外卷）
	//   tool     — 外圈环蛇（16 个外圈点顺时针循环，内点静置）
	//   blocked  — 中心心跳（径向慢脉冲，低亮度）
	// 停下来的静态画面也各不相同：中心渐变 / X 对角 / 外圈 / 只亮中心。
	// 黑白灰用 currentColor + opacity 表达；active=false 或 reduced-motion 时停动画。
	import { cn } from '$helper/utils.js'

	export type ThinkingMatrixPhase = 'running' | 'thinking' | 'tool' | 'blocked'

	const ROW_COUNTS = [3, 5, 7, 7, 7, 5, 3] as const
	const ROWS = ROW_COUNTS.length
	const MAX_COLS = 7
	const ROW_PITCH = Math.sqrt(3) / 2
	const MIDDLE_ROW = Math.floor(ROWS / 2)

	/// 行内第 j 个点落在 7 列网格的哪一列（短行居中）。
	function gridCol(row: number, j: number): number {
		const n = ROW_COUNTS[row]
		return ((MAX_COLS - n) >> 1) + j + 1 // 1-based
	}

	interface Dot {
		key: string
		row: number
		col: number
		/// 到中心的归一距离（0 中心 .. 1 最外）
		radius: number
		/// 到中心的方位角，以整圈为 1（0..1）
		angle: number
		/// 到最近一条对角线的距离（0 在 X 上）
		diagGap: number
		/// 外圈序号（顺时针），-1 表示内点
		perimIndex: number
	}

	// 外圈 16 点，顺时针：顶行 → 右侧 → 底行 → 左侧。
	const PERIMETER = [
		'0:0', '0:1', '0:2',
		'1:4', '2:6', '3:6', '4:6', '5:4',
		'6:2', '6:1', '6:0',
		'5:0', '4:0', '3:0', '2:0', '1:0',
	] as const
	const PERIM_INDEX = new Map<string, number>(PERIMETER.map((key, index) => [key, index]))

	const dots: readonly Dot[] = (() => {
		const raw = ROW_COUNTS.flatMap((count, row) =>
			Array.from({ length: count }, (_, j) => {
				const x = j - (count - 1) / 2
				const y = (row - MIDDLE_ROW) * ROW_PITCH
				return {
					key: `${row}:${j}`,
					row,
					col: gridCol(row, j),
					distance: Math.hypot(x, y),
					angle: ((Math.atan2(y, x) / (Math.PI * 2)) % 1 + 1) % 1,
					diagGap: Math.abs(Math.abs(x) - Math.abs(y)),
					perimIndex: PERIM_INDEX.get(`${row}:${j}`) ?? -1,
				}
			}),
		)
		const maxDistance = Math.max(...raw.map((dot) => dot.distance))
		return raw.map((dot) => ({
			...dot,
			radius: maxDistance > 0 ? dot.distance / maxDistance : 0,
		}))
	})()

	let {
		phase = 'running',
		size = 12,
		dotSize = 1.3,
		speed = 1,
		active = true,
		color,
		class: className,
	}: {
		phase?: ThinkingMatrixPhase
		active?: boolean
		/** 点阵整体高度（与同行文字行高一致） */
		size?: number
		/** 中心点的直径（外圈按距离略小） */
		dotSize?: number
		speed?: number
		color?: string
		class?: string
	} = $props()

	// 布局由高度驱动：size 是点阵总高，横向宽度按菱形比例自适应。
	const rowGap = $derived((size - dotSize * ROWS) / (ROWS - 1))
	const colPitch = $derived(rowGap / ROW_PITCH + dotSize)
	const colGap = $derived(colPitch - dotSize)
	const width = $derived(dotSize * MAX_COLS + colGap * (MAX_COLS - 1))
	const height = $derived(size)

	const cells = $derived(
		dots.map((dot) => {
			let animClass: string
			let delay = 0
			let peak = 1
			let scalePeak = 1.4
			let still: number

			if (phase === 'thinking') {
				// 双臂螺旋：两条臂从中心向外卷（180° 旋转对称）。
				animClass = 'dmx-thinking'
				delay = (dot.angle * 2 + dot.radius * 0.55) % 1
				scalePeak = 1.45
				still = dot.diagGap === 0 ? 0.92 : dot.diagGap === 1 ? 0.42 : 0.12
			} else if (phase === 'tool') {
				// 外圈环蛇：16 个外圈点依次点亮，内点静置；静态时外圈成环。
				if (dot.perimIndex >= 0) {
					animClass = 'dmx-tool'
					delay = dot.perimIndex / PERIMETER.length
					scalePeak = 1.5
					still = 0.82
				} else {
					animClass = 'dmx-static'
					peak = 0.2
					still = 0.12
				}
			} else if (phase === 'blocked') {
				// 中心心跳：径向慢脉冲，低亮度；静态时只亮中心。
				animClass = 'dmx-blocked'
				delay = dot.radius * 0.45
				peak = 0.55
				scalePeak = 1.15
				still = 0.1 + (1 - dot.radius) * 0.5
			} else {
				// 三臂旋转扫光：3 个对称臂绕中心旋转（120° 旋转对称）。
				animClass = 'dmx-running'
				delay = (dot.angle * 3) % 1
				scalePeak = 1.4
				still = 0.14 + (1 - dot.radius) * 0.62
			}

			const cellClass = !active && animClass !== 'dmx-static' ? 'dmx-idle' : animClass
			// 中心略大、外圈略小。
			const cellSize = dotSize * (1.15 - 0.3 * dot.radius)
			return {
				key: dot.key,
				gridRow: dot.row + 1,
				gridColumn: dot.col,
				className: cellClass,
				style:
					`--dmx-size: ${cellSize.toFixed(2)}px;` +
					` --dmx-delay: ${delay.toFixed(3)};` +
					` --dmx-peak: ${peak.toFixed(2)};` +
					` --dmx-scale-peak: ${scalePeak.toFixed(2)};` +
					` --dmx-still: ${still.toFixed(2)};`,
			}
		}),
	)
</script>

<div
	class={cn('dmx-root', className)}
	style={`--dmx-speed: ${1 / Math.max(speed, 0.1)}; width: ${width}px; height: ${height}px; ${color ? `color: ${color}` : ''}`}
	role="img"
	aria-hidden="true"
	data-matrix-phase={phase}
>
	<div class="dmx-grid" style={`gap: ${rowGap}px ${colGap}px;`}>
		{#each cells as cell (cell.key)}
			<span
				class={cn('dmx-dot', cell.className)}
				style={cell.style}
				style:grid-row={cell.gridRow}
				style:grid-column={cell.gridColumn}
			></span>
		{/each}
	</div>
</div>

<style>
	.dmx-root {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		vertical-align: middle;
		flex-shrink: 0;
		--dmx-cycle: 1500ms;
	}

	.dmx-grid {
		display: grid;
		grid-template-columns: repeat(7, minmax(0, 1fr));
		grid-template-rows: repeat(7, minmax(0, 1fr));
		place-items: center;
	}

	.dmx-dot {
		display: block;
		width: var(--dmx-size);
		height: var(--dmx-size);
		border-radius: 999px;
		background: currentColor;
		opacity: var(--dmx-still, 0.24);
		transform-origin: center;
		will-change: opacity, transform;
	}

	/* 三臂旋转扫光（running） */
	.dmx-running {
		--dmx-total: calc(var(--dmx-cycle) * var(--dmx-speed, 1));
		animation: dmx-beam var(--dmx-total) linear infinite;
		animation-delay: calc(-1 * var(--dmx-delay, 0) * var(--dmx-total));
	}

	/* 双臂螺旋（thinking） */
	.dmx-thinking {
		--dmx-total: calc(var(--dmx-cycle) * 1.3 * var(--dmx-speed, 1));
		animation: dmx-spiral var(--dmx-total) linear infinite;
		animation-delay: calc(-1 * var(--dmx-delay, 0) * var(--dmx-total));
	}

	/* 外圈环蛇（tool） */
	.dmx-tool {
		--dmx-total: calc(var(--dmx-cycle) * 0.8 * var(--dmx-speed, 1));
		animation: dmx-snake var(--dmx-total) linear infinite;
		animation-delay: calc(-1 * var(--dmx-delay, 0) * var(--dmx-total));
	}

	/* 中心心跳（blocked） */
	.dmx-blocked {
		--dmx-total: calc(var(--dmx-cycle) * 2 * var(--dmx-speed, 1));
		animation: dmx-beat var(--dmx-total) ease-in-out infinite;
		animation-delay: calc(-1 * var(--dmx-delay, 0) * var(--dmx-total));
	}

	.dmx-static,
	.dmx-idle {
		animation: none !important;
		opacity: var(--dmx-still, 0.24);
	}

	@keyframes dmx-beam {
		0% {
			opacity: var(--dmx-peak, 1);
			transform: scale(var(--dmx-scale-peak, 1.4));
		}
		18% {
			opacity: calc(0.42 * var(--dmx-peak, 1));
			transform: scale(1.04);
		}
		50%,
		100% {
			opacity: calc(0.12 * var(--dmx-peak, 1));
			transform: scale(0.8);
		}
	}

	@keyframes dmx-spiral {
		0% {
			opacity: var(--dmx-peak, 1);
			transform: scale(var(--dmx-scale-peak, 1.45));
		}
		16% {
			opacity: calc(0.4 * var(--dmx-peak, 1));
			transform: scale(1.02);
		}
		48%,
		100% {
			opacity: calc(0.12 * var(--dmx-peak, 1));
			transform: scale(0.8);
		}
	}

	@keyframes dmx-snake {
		0% {
			opacity: var(--dmx-peak, 1);
			transform: scale(var(--dmx-scale-peak, 1.5));
		}
		12% {
			opacity: calc(0.45 * var(--dmx-peak, 1));
			transform: scale(1.05);
		}
		40%,
		100% {
			opacity: calc(0.14 * var(--dmx-peak, 1));
			transform: scale(0.82);
		}
	}

	@keyframes dmx-beat {
		0%,
		100% {
			opacity: calc(0.15 * var(--dmx-peak, 1));
			transform: scale(0.82);
		}
		16% {
			opacity: var(--dmx-peak, 1);
			transform: scale(var(--dmx-scale-peak, 1.15));
		}
		40% {
			opacity: calc(0.45 * var(--dmx-peak, 1));
			transform: scale(0.98);
		}
	}

	@media (prefers-reduced-motion: reduce) {
		.dmx-dot {
			animation: none !important;
			opacity: var(--dmx-still, 0.24);
		}
	}
</style>
