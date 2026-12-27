import { describe, expect, it } from 'vitest'
import { GRID, MATRIX_COLORS, matrixLight, type MatrixEffect } from './state_lights.js'

const EFFECTS = Object.keys(MATRIX_COLORS) as MatrixEffect[]

describe('统一状态点阵的亮度函数', () => {
	it('每个状态、每个相位下亮度都是 0..1 的有限数', () => {
		for (const effect of EFFECTS) {
			for (let step = 0; step < 24; step += 1) {
				const p = step / 24
				for (let r = 0; r < GRID; r += 1) {
					for (let c = 0; c < GRID; c += 1) {
						const light = matrixLight(effect, r, c, p)
						expect(Number.isFinite(light), `${effect} ${r},${c} p=${p}`).toBe(true)
						expect(light, `${effect} ${r},${c} p=${p}`).toBeGreaterThanOrEqual(0)
						expect(light, `${effect} ${r},${c} p=${p}`).toBeLessThanOrEqual(1)
					}
				}
			}
		}
	})

	it('idle 是静止帧：不同相位亮度不变', () => {
		const a = Array.from({ length: GRID * GRID }, (_, k) => matrixLight('idle', (k / GRID) | 0, k % GRID, 0.1))
		const b = Array.from({ length: GRID * GRID }, (_, k) => matrixLight('idle', (k / GRID) | 0, k % GRID, 0.7))
		expect(a).toEqual(b)
		expect(Math.max(...a)).toBeGreaterThan(0.4)
	})

	it('uploading 的箭头随时间整体上移（亮点的最低行变小），底部基线一直在', () => {
		const lowestLitRow = (p: number): number => {
			let lowest = -1
			for (let r = 0; r < 9; r += 1) {
				for (let c = 0; c < GRID; c += 1) {
					if (matrixLight('uploading', r, c, p) > 0.4) lowest = Math.max(lowest, r)
				}
			}
			return lowest
		}
		const early = lowestLitRow(0.45)
		const later = lowestLitRow(0.65)
		expect(early).toBeGreaterThan(later)
		// 基线（第 9 行）不随箭头移动。
		expect(matrixLight('uploading', 9, 5, 0.2)).toBeGreaterThan(0.5)
		expect(matrixLight('uploading', 9, 5, 0.8)).toBeGreaterThan(0.5)
	})

	it('thinking 中心永远亮；done 的打勾格常亮', () => {
		for (const p of [0, 0.25, 0.5, 0.75]) {
			expect(matrixLight('thinking', 5, 5, p)).toBeGreaterThan(0.5)
			expect(matrixLight('done', 7, 5, p)).toBeGreaterThan(0.8)
		}
	})

	it('writing 底行从 1 个点逐步打满', () => {
		const bottomLit = (p: number): number => {
			let lit = 0
			for (let c = 0; c < GRID; c += 1) if (matrixLight('writing', 8, c, p) > 0.3) lit += 1
			return lit
		}
		expect(bottomLit(0.05)).toBeLessThan(bottomLit(0.2))
	})
})
