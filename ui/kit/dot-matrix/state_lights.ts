// 统一的状态点阵：11×11 点阵，逐帧亮度 0..1 的纯函数。
// 参照 Agent states 参考图（8 个状态）：每态都是一张局部图案在有限框里
// 做整体位移 / 明暗变化（不换贴图，不依赖 SVG 或字体）。
// 组件只负责帧循环与渲染（state_matrix.svelte）。
export const GRID = 11
const N = GRID
const C = (N - 1) / 2
const TAU = Math.PI * 2

export type MatrixEffect =
	| 'listening'
	| 'searching'
	| 'thinking'
	| 'writing'
	| 'coding'
	| 'uploading'
	| 'syncing'
	| 'done'
	| 'error'
	| 'idle'

/** 每个状态的发光色（参考图配色，error / idle 为补充态自定）。 */
export const MATRIX_COLORS: Record<MatrixEffect, string> = {
	listening: '#ff6b5c',
	searching: '#4a9eff',
	thinking: '#ffa940',
	writing: '#a98bff',
	coding: '#5ab0ff',
	uploading: '#ff9e4a',
	syncing: '#a07bff',
	done: '#ff5c86',
	error: '#ff5c5c',
	idle: '#8b909a',
}

const mod = (v: number, m: number): number => ((v % m) + m) % m
const clamp01 = (v: number): number => (v < 0 ? 0 : v > 1 ? 1 : v)
const clamp = (v: number, a: number, b: number): number => (v < a ? a : v > b ? b : v)
const pulse = (x: number, c: number, f: number): number => Math.max(0, 1 - Math.abs(x - c) / f)

// ── 各状态的像素图案（相对坐标，随整体位移在窗口里滚动/移动） ──

/** uploading：向上箭头（尖端在上，行 0 为尖端列偏移）。 */
const ARROW_CELLS: readonly (readonly [number, number])[] = [
	[0, 0],
	[1, -1],
	[1, 0],
	[1, 1],
	[2, -2],
	[2, -1],
	[2, 0],
	[2, 1],
	[2, 2],
	[3, 0],
	[4, 0],
	[5, 0],
]

/** coding：左右尖括号（相对中心列的列偏移）。 */
const CHEVRON_LEFT: readonly (readonly [number, number])[] = [
	[3, -2],
	[4, -3],
	[5, -4],
	[6, -3],
	[7, -2],
]
const CHEVRON_RIGHT: readonly (readonly [number, number])[] = [
	[3, 2],
	[4, 3],
	[5, 4],
	[6, 3],
	[7, 2],
]

/** done：打勾。 */
const CHECK_CELLS: readonly (readonly [number, number])[] = [
	[5, -2],
	[6, -1],
	[7, 0],
	[6, 1],
	[5, 2],
	[4, 3],
]

/** error：叉（补充态）。 */
const CROSS_CELLS: readonly (readonly [number, number])[] = [
	[3, -2],
	[4, -1],
	[5, 0],
	[6, 1],
	[7, 2],
	[3, 2],
	[4, 1],
	[6, -1],
	[7, -2],
]

function has(cells: readonly (readonly [number, number])[], r: number, c: number): boolean {
	for (const [cr, cc] of cells) {
		if (cr === r && C + cc === c) return true
	}
	return false
}

function near(cells: readonly (readonly [number, number])[], r: number, c: number, tolerance: number): number {
	let best = 0
	for (const [cr, cc] of cells) {
		const d = Math.hypot(r - cr, c - (C + cc))
		best = Math.max(best, 1 - d / tolerance)
	}
	return best
}

/** 某个状态在相位 p（0..1 循环）时，网格格 (r,c) 的亮度 0..1。 */
export function matrixLight(effect: MatrixEffect, r: number, c: number, p: number): number {
	const dx = c - C
	const dy = r - C
	const dist = Math.hypot(dx, dy)
	const angle = mod(Math.atan2(dy, dx) / TAU, 1)

	switch (effect) {
		case 'listening': {
			// 5 根竖条（列 1,3,5,7,9），高度随时间波动，居中。
			if (c % 2 !== 1 || c < 1 || c > 9) return 0
			const b = (c - 1) / 2
			const h = clamp(
				6.4 + 2.1 * Math.sin(TAU * (p + b * 0.17)) + 1.2 * Math.sin(TAU * (2 * p + b * 0.31)),
				4.2,
				9.6,
			)
			const ady = Math.abs(dy)
			if (ady > h / 2) return 0
			return h / 2 - ady < 0.7 ? 0.62 : 0.96 - 0.28 * (ady / 5)
		}
		case 'searching': {
			// 方框描边常亮（暗蓝），3×3 亮块在框内绕圈移动。
			const frame = r >= 1 && r <= 9 && c >= 1 && c <= 9 && (r === 1 || r === 9 || c === 1 || c === 9)
			const bx = clamp(5 + 2.8 * Math.cos(TAU * p), 2, 8)
			const by = clamp(5 + 2.8 * Math.sin(TAU * p), 2, 8)
			const block = Math.max(0, 1 - Math.hypot(r - by, c - bx) / 2.0)
			const b = block > 0 ? 0.55 + 0.45 * block : 0
			if (frame) return Math.max(b, 0.3)
			return b
		}
		case 'thinking': {
			// 三圈波浪由中心向外扩散（半径循环上移），中心常亮 + 淡底。
			let l = dist < 0.5 ? 0.72 : 0
			for (let k = 0; k < 3; k++) {
				const rr = mod(k * 2.2 + p * 6.6, 6.6)
				const g = pulse(dist, rr, 0.85) * (1 - rr / 9.5)
				if (g > l) l = g
			}
			if (dist < 4.8) l = Math.max(l, 0.14 * (1 - dist / 6))
			return clamp01(l)
		}
		case 'writing': {
			// 4 行文字（行 2,4,6,8）；底行逐点打出，写完整体上滚一行。
			if (r % 2 !== 0) return 0
			const rowIdx = (r - 2) / 2 // 0 顶 .. 3 底
			if (rowIdx < 0 || rowIdx > 3) return 0
			const LENS = [10, 6, 10, 4, 8, 7, 9, 5]
			const linesDone = Math.floor(p * 4)
			const curLine = linesDone
			const frac = p * 4 - linesDone
			const age = 3 - rowIdx // 0 = 底行（正在写）
			const lineNo = curLine - age
			if (lineNo < 0) return 0
			const len = LENS[lineNo % LENS.length]!
			if (c < 1 || c >= 11) return 0
			const typed = age === 0 ? Math.max(1, Math.ceil(frac * len)) : len
			if (c - 1 >= typed) return 0
			const isCursor = age === 0 && c - 1 === typed - 1
			if (age === 0) return isCursor ? 1 : 0.98
			return [0, 0.66, 0.46, 0.3][age] ?? 0.3
		}
		case 'coding': {
			// 尖括号左右开合 + 中心点闪。
			const shift = Math.round(1.3 * Math.sin(TAU * p))
			const pulseDot = 0.55 + 0.45 * Math.max(0, Math.cos(TAU * p))
			if (r === 5 && c === 5) return pulseDot
			let best = 0
			for (const [cr, cc] of CHEVRON_LEFT) {
				if (cr === r && C + cc - shift === c) best = Math.max(best, 0.95)
			}
			for (const [cr, cc] of CHEVRON_RIGHT) {
				if (cr === r && C + cc + shift === c) best = Math.max(best, 0.95)
			}
			return best
		}
		case 'uploading': {
			// 箭头从底部出现、向上穿出窗口（整体位移，边框裁剪）+ 底部基线。
			const baseline = r === 9 && c >= 1 && c <= 9 ? 0.7 : 0
			const yTip = 12.5 - p * 19
			let best = 0
			for (const [ar, ac] of ARROW_CELLS) {
				const ry = r - (yTip + ar)
				if (Math.abs(ry) < 0.6 && C + ac === c) best = Math.max(best, 0.95 - Math.abs(ry) * 0.3)
			}
			return Math.max(baseline, best)
		}
		case 'syncing': {
			// 圆环 + 一段更亮的弧绕圈跑（弧在环上位移）。
			const ring = pulse(dist, 4.0, 1.15)
			if (ring <= 0) return 0
			const diff = mod(p - angle, 1)
			const glow = diff < 0.42 ? Math.pow(1 - diff / 0.42, 2.2) : 0
			return clamp01(ring * (0.22 + 0.78 * glow))
		}
		case 'done': {
			// 打勾常亮 + 一圈圈向外扩散的波纹。
			let l = 0
			if (has(CHECK_CELLS, r, c)) l = 0.92 + 0.08 * Math.cos(TAU * p)
			const w = mod((dist / 6) * 1.6 - p * 1.6, 1)
			const wave = pulse(w, 0.16, 0.16) * 0.62 * clamp01((5.2 - Math.abs(dist - 3.4)) / 2.2)
			return Math.max(l, wave)
		}
		case 'error': {
			// 红叉 + 光晕呼吸（补充态）。
			let l = 0
			if (near(CROSS_CELLS, r, c, 0.8) > 0.3) l = 0.82 + 0.18 * Math.sin(TAU * p)
			const halo = pulse(dist, 2.6 + 1.4 * Math.sin(TAU * p), 0.8) * 0.35
			return clamp01(Math.max(l, halo))
		}
		case 'idle':
		default: {
			// 空闲：静止的暗点（中心微光）。
			if (r === 5 && c === 5) return 0.5
			if ((r === 5 && (c === 4 || c === 6)) || (c === 5 && (r === 4 || r === 6))) return 0.32
			return 0
		}
	}
}
