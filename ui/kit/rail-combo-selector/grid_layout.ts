// 沿连续的蛇形网格分配分组；相邻位置四向连通，完整行不留空洞。
export type GridCell = { row: number; col: number }

export function packGridGroups(counts: readonly number[], columns: number) {
	const cells = new Map<string, number>()
	let cursor = 0
	const groups = counts.map((count, group) => {
		const positions = Array.from({ length: count }, () => {
			const row = Math.floor(cursor / columns)
			const offset = cursor % columns
			const col = row % 2 === 0 ? offset : columns - 1 - offset
			cursor += 1
			cells.set(`${row},${col}`, group)
			return { row, col }
		})
		// 模型阅读顺序独立于蛇形路径，始终从上到下、从左到右。
		return positions.sort((a, b) => a.row - b.row || a.col - b.col)
	})
	return { groups, cells, rows: Math.ceil(cursor / columns) }
}
