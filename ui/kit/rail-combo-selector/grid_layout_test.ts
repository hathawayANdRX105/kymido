import { describe, expect, it } from 'vitest'
import { packGridGroups } from './grid_layout.js'

function expectPacked(counts: number[], columns: number): void {
	const layout = packGridGroups(counts, columns)
	const total = counts.reduce((sum, count) => sum + count, 0)
	expect(layout.rows).toBe(Math.ceil(total / columns))
	expect(layout.cells.size).toBe(total)
	expect(layout.groups.map((group) => group.length)).toEqual(counts)
	for (let row = 0; row < layout.rows - 1; row += 1)
		for (let col = 0; col < columns; col += 1)
			expect(layout.cells.has(`${row},${col}`), `空洞 ${row},${col}`).toBe(true)

	for (const [group, positions] of layout.groups.entries()) {
		const first = positions[0]
		if (!first) continue
		const visited = new Set<string>()
		const pending = [first]
		for (const { row, col } of pending) {
			const key = `${row},${col}`
			if (visited.has(key)) continue
			visited.add(key)
			for (const [dr, dc] of [
				[1, 0],
				[-1, 0],
				[0, 1],
				[0, -1],
			]) {
				const next = { row: row + dr!, col: col + dc! }
				if (
					layout.cells.get(`${next.row},${next.col}`) === group &&
					!visited.has(`${next.row},${next.col}`)
				)
					pending.push(next)
			}
		}
		expect(visited.size, `分组 ${group} 必须四向连通`).toBe(positions.length)
		for (let index = 0; index < positions.length; index += 1) {
			const current = positions[index]!
			expect(layout.cells.get(`${current.row},${current.col}`)).toBe(group)
			const previous = positions[index - 1]
			if (previous)
				expect(
					current.row > previous.row ||
						(current.row === previous.row && current.col > previous.col),
				).toBe(true)
		}
	}
}

describe('分组模型的紧凑网格布局', () => {
	it('空分组和没有选项的渠道不占格子', () => {
		expectPacked([], 4)
		expectPacked([0, 0], 2)
	})

	it('截图中的多渠道筛选组合不会在中间留洞', () => {
		for (let columns = 2; columns <= 6; columns += 1)
			expectPacked([1, 1, 1, 1, 1, 1, 2, 5, 1, 1, 1, 2, 3, 7], columns)
	})

	it('跨行渠道保持连通，后续渠道填满上一渠道的凹口', () => {
		const layout = packGridGroups([3, 4, 1], 4)
		expect(layout.groups[1]).toEqual([
			{ row: 0, col: 3 },
			{ row: 1, col: 1 },
			{ row: 1, col: 2 },
			{ row: 1, col: 3 },
		])
		expect(layout.groups[2]).toEqual([{ row: 1, col: 0 }])
		expectPacked([3, 4, 1], 4)
	})

	it.each([1, 2, 3, 4, 5, 6])('%i 列下不同模型数不漏模型、不重叠且每个渠道连通', (columns) => {
		for (let seed = 0; seed < 40; seed += 1) {
			const counts = Array.from({ length: seed % 13 }, (_, index) => (seed * 17 + index * 11) % 33)
			expectPacked(counts, columns)
		}
		expectPacked([1, 80, 3, 2, 50], columns)
	})
})
