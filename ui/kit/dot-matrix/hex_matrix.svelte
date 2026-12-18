<script lang="ts">
	// 六边形点阵指示器：移植自 sv-matrix 的 Hex1 / Hex3
	// （参考副本在 homono/ui-refs/sv-matrix），两种图案内聚在本组件：
	//   variant: hex1 = 外圈双头扫光；hex3 = 对角双带 + 中心闪
	//   mode:    idle 全暗；active 按 variant 动画；ended 全亮
	import { cn } from '$helper/utils.js'
	import { onMount } from 'svelte'

	let {
		variant = 'hex1',
		mode = 'active',
		size = 33,
		dotSize = 5,
		speed = 1.2,
		label = '',
		class: className,
	}: {
		variant?: 'hex1' | 'hex3'
		mode?: 'idle' | 'active' | 'ended'
		size?: number
		dotSize?: number
		speed?: number
		label?: string
		class?: string
	} = $props()

	// 六边形网格：5 行的点数，行距按等边三角形比例。
	const ROW_COUNTS = [3, 4, 5, 4, 3]
	const ROW_PITCH = Math.sqrt(3) / 2

	// hex1 的 12 个外圈格坐标（顺时针）。
	const PATH = [
		'0,0',
		'0,1',
		'0,2',
		'1,3',
		'2,4',
		'3,3',
		'4,2',
		'4,1',
		'4,0',
		'3,0',
		'2,0',
		'1,0',
	] as const
	const PATH_LEN = PATH.length
	const BASE_OPACITY = 0.1
	const MID_OPACITY = 0.2
	const HIGH_OPACITY = 0.96
	const CENTER_OPACITY = 0.1
	const TRAIL_SPAN = 5

	// 布局尺寸：全部由 size / dotSize 派生，props 变化时自动重算。
	const gap = $derived(Math.max(1, Math.floor((size - dotSize * 5) / 4)))
	const colPitch = $derived(dotSize + gap)
	const rowGap = $derived(Math.max(1, colPitch * ROW_PITCH - dotSize))
	const width = $derived(dotSize * 5 + gap * 4)
	const height = $derived(dotSize * 5 + rowGap * 4)

	/// 动画相位 0..1；reduced-motion 时停在初始值。
	let phase = $state(0.08)

	// ── 通用数学 ────────────────────────────────────────────
	function modF(value: number, modulo: number): number {
		return ((value % modulo) + modulo) % modulo
	}

	function smoothstep01(edge0: number, edge1: number, x: number): number {
		const t = Math.max(0, Math.min(1, (x - edge0) / (edge1 - edge0)))
		return t * t * (3 - 2 * t)
	}

	// ── hex1：外圈双头光带 ───────────────────────────────────
	function glowAlongPath(head: number, pathIndex: number | null): number {
		if (pathIndex === null) return BASE_OPACITY
		const distance = modF(head - pathIndex, PATH_LEN)
		const glow = 1 - smoothstep01(0, TRAIL_SPAN, distance)
		return BASE_OPACITY + glow * (HIGH_OPACITY - BASE_OPACITY)
	}

	function hex1Opacity(id: string, current: number): number {
		if (id === '2,2') return CENTER_OPACITY
		const pathIndex = PATH.indexOf(id as (typeof PATH)[number])
		const normalized = pathIndex === -1 ? null : pathIndex
		const headA = current * PATH_LEN
		const headB = modF(headA + PATH_LEN / 2, PATH_LEN)
		const perimeterGlow = Math.max(
			glowAlongPath(headA, normalized),
			glowAlongPath(headB, normalized) * 0.74,
		)
		if (normalized !== null) return Math.min(HIGH_OPACITY, perimeterGlow)
		const col = Number(id.split(',')[1])
		return Math.max(BASE_OPACITY, col === 2 ? MID_OPACITY : 0.18)
	}

	// ── hex3：两条对角光带反向扫过，中心交汇时闪一下 ─────────
	function pointForCell(row: number, col: number): { x: number; y: number } {
		const count = ROW_COUNTS[row] ?? 1
		return { x: col - (count - 1) / 2, y: (row - 2) * ROW_PITCH }
	}

	function triangularWave(value: number): number {
		const wrapped = ((value % 1) + 1) % 1
		return 1 - Math.abs(wrapped * 2 - 1)
	}

	function bandGlow(distance: number): number {
		return Math.max(0, 1 - Math.abs(distance) / 0.55)
	}

	function hex3Opacity(row: number, col: number, current: number): number {
		const { x, y } = pointForCell(row, col)
		const sweep = triangularWave(current) * 3.9 - 1.95
		const diagA = x * 0.86 + y * 0.5
		const diagB = x * -0.86 + y * 0.5
		const gateA = bandGlow(diagA - sweep)
		const gateB = bandGlow(diagB + sweep)
		const centerDistance = Math.sqrt(x * x + y * y)
		const centerFlash =
			Math.max(0, 1 - Math.abs(sweep) / 0.68) * Math.max(0, 1 - centerDistance / 1.9)
		const wake = 0.16 * Math.max(0, 1 - Math.abs(y - sweep * 0.22) / 1.2)
		return Math.min(0.96, 0.08 + gateA * 0.7 + gateB * 0.7 + centerFlash * 0.42 + wake)
	}

	// ── 状态 → 单点透明度 ────────────────────────────────────
	function opacityForCell(id: string, row: number, col: number, current: number): number {
		if (mode === 'idle') return 0.12
		if (mode === 'ended') return 0.96
		return variant === 'hex3' ? hex3Opacity(row, col, current) : hex1Opacity(id, current)
	}

	// ── 动画驱动 ────────────────────────────────────────────
	onMount(() => {
		const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
		const started = performance.now()
		const cycle = variant === 'hex3' ? 1850 : 1500
		let frame = 0
		const tick = (now: number) => {
			if (!reduced.matches) phase = ((now - started) / (cycle / Math.max(speed, 0.1))) % 1
			frame = requestAnimationFrame(tick)
		}
		frame = requestAnimationFrame(tick)
		return () => cancelAnimationFrame(frame)
	})
</script>

<div
	role={label ? 'status' : undefined}
	aria-label={label || undefined}
	aria-hidden={label ? undefined : 'true'}
	class={cn(
		'inline-flex flex-col items-center justify-center text-current',
		variant === 'hex3' && 'text-warning',
		className,
	)}
	style:width={`${width}px`}
	style:height={`${height}px`}
	style:gap={`${rowGap}px`}
>
	{#each ROW_COUNTS as count, row (row)}
		<div class="flex justify-center" style:gap={`${gap}px`}>
			{#each Array.from({ length: count }, (_, col) => col) as col (col)}
				<span
					class="block rounded-full bg-current"
					style:width={`${dotSize}px`}
					style:height={`${dotSize}px`}
					style:opacity={opacityForCell(`${row},${col}`, row, col, phase)}
				></span>
			{/each}
		</div>
	{/each}
</div>
