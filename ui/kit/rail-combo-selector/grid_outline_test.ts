import { describe, expect, it } from 'vitest'
import { traceGridOutlines, type GridGeometry } from './grid_outline.js'

const geometry: GridGeometry = {
	cellWidth: 108,
	cellHeight: 40,
	gapX: 16,
	gapY: 16,
	originX: 0,
	originY: 12,
	separation: 8,
}

function contains(path: string, x: number, y: number): boolean {
	let inside = false
	for (const part of path.split('Z')) {
		const points = [...part.matchAll(/[ML]([\d.-]+) ([\d.-]+)/g)].map((match) => [
			Number(match[1]),
			Number(match[2]),
		])
		for (let index = 0; index < points.length; index += 1) {
			const [ax, ay] = points[index]!
			const [bx, by] = points[(index + 1) % points.length]!
			if (ay! > y !== by! > y && x < ((bx! - ax!) * (y - ay!)) / (by! - ay!) + ax!) inside = !inside
		}
	}
	return inside
}

function pathLoops(path: string): [number, number][][] {
	return path
		.split('Z')
		.filter(Boolean)
		.map((loop) =>
			[...loop.matchAll(/[ML]([\d.-]+) ([\d.-]+)/g)].map((match) => [
				Number(match[1]),
				Number(match[2]),
			]),
		)
}

describe('渠道网格的闭合轮廓', () => {
	it('空网格不生成轮廓', () => {
		expect(traceGridOutlines(new Map(), geometry)).toEqual([])
	})

	it('L 形渠道使用单个闭合轮廓并允许其他渠道填入凹口', () => {
		const outlines = traceGridOutlines(
			new Map([
				['0,0', 0],
				['0,1', 0],
				['1,0', 0],
				['1,1', 1],
			]),
			geometry,
		)
		expect(outlines).toHaveLength(2)
		expect(outlines[0]!.path.match(/M/g)).toHaveLength(1)
		expect(outlines[0]!.path.endsWith(' Z')).toBe(true)
		expect(contains(outlines[0]!.path, 178, 88)).toBe(false)
		expect(contains(outlines[1]!.path, 178, 88)).toBe(true)
	})

	it('给相邻渠道的两条虚线各留出 8px 间隔', () => {
		const outlines = traceGridOutlines(
			new Map([
				['0,0', 0],
				['0,1', 1],
			]),
			geometry,
		)
		expect(outlines[0]!.path).toContain('120')
		expect(outlines[1]!.path).toContain('128')
	})

	it('合并直线边，避免每个格子端点重复成短折线', () => {
		const line = traceGridOutlines(
			new Map([
				['0,0', 0],
				['0,1', 0],
				['0,2', 0],
			]),
			geometry,
		)[0]!
		const points = pathLoops(line.path)[0]!
		expect(points).toHaveLength(4)
	})

	it('圆角保持轮廓闭合并沿四个转角平滑过渡', () => {
		const outline = traceGridOutlines(new Map([['0,0', 0]]), {
			...geometry,
			cornerRadius: 4,
		})[0]!
		expect(outline.path.match(/Q/g)).toHaveLength(4)
		expect(outline.path).toContain('Q124 12 124 16')
		expect(outline.path).toContain('Q124 68 120 68')
		expect(outline.path.endsWith(' Z')).toBe(true)
	})

	it('同一直边部分邻接其他渠道时仍保持水平或垂直', () => {
		const outline = traceGridOutlines(
			new Map([
				['0,0', 0],
				['1,0', 0],
				['0,1', 1],
			]),
			geometry,
		)[0]!
		const points = pathLoops(outline.path)[0]!
		expect(points).toHaveLength(4)
		for (let index = 0; index < points.length; index += 1) {
			const [ax, ay] = points[index]!
			const [bx, by] = points[(index + 1) % points.length]!
			expect(ax === bx || ay === by).toBe(true)
		}
	})

	it('遍历三乘三网格的所有双渠道分配时，每个模型的四角仅被自身渠道包围', () => {
		for (let mask = 0; mask < 512; mask += 1) {
			const cells = new Map<string, number>()
			for (let index = 0; index < 9; index += 1)
				cells.set(`${Math.floor(index / 3)},${index % 3}`, (mask >> index) & 1)
			const outlines = traceGridOutlines(cells, geometry)
			for (let index = 0; index < 9; index += 1) {
				const row = Math.floor(index / 3)
				const col = index % 3
				const owner = cells.get(`${row},${col}`)
				for (const [dx, dy] of [
					[10, 10],
					[98, 10],
					[10, 30],
					[98, 30],
				]) {
					for (const outline of outlines) {
						expect(
							contains(outline.path, col * 124 + dx!, 12 + row * 56 + dy!),
							`mask=${mask}, row=${row}, col=${col}`,
						).toBe(outline.group === owner)
					}
				}
			}
		}
	})

	it('有洞的渠道保留内边界且不包入洞中的模型', () => {
		const cells = new Map<string, number>()
		for (let row = 0; row < 3; row += 1)
			for (let col = 0; col < 3; col += 1)
				cells.set(`${row},${col}`, row === 1 && col === 1 ? 1 : 0)
		const ring = traceGridOutlines(cells, geometry).find((outline) => outline.group === 0)!
		expect(ring.path.match(/M/g)).toHaveLength(2)
		expect(contains(ring.path, 178, 88)).toBe(false)
		expect(contains(ring.path, 54, 32)).toBe(true)
	})
})
