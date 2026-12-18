// 渠道筛选菜单把每个模型作为响应式网格中的一个格子，并沿格子归属生成渠道轮廓。
// 轮廓从网格邻接关系推导，不参与筛选状态，也不单独占用卡片空间。
// 布局保证同渠道模型四向连通，让不同渠道可以填入凹口。SVG 边界再表达连通区域和渠道名。
// 目标是在模型数量变化、搜索结果变化和列数变化时，保持紧凑、可读且归属稳定的选择界面。

// 点与有向边始终使用整数网格坐标，直到最终映射到 SVG 像素位置。
type Point = { x: number; y: number }
type Edge = { start: Point; end: Point; direction: number; inset: number }
export type GridOutline = { group: number; path: string }

// 尺寸和间隔由组件布局传入，轮廓算法不依赖 DOM 或具体卡片样式。
export type GridGeometry = {
	cellWidth: number
	cellHeight: number
	gapX: number
	gapY: number
	originX: number
	originY: number
	separation: number
	cornerRadius?: number
}

const pointKey = ({ x, y }: Point): string => `${x},${y}`

// 只有不同渠道共享的格子边需要错开，保证两条边界各自留出半个间距。
function edgeInset(neighbor: number | undefined, group: number, separation: number): number {
	return neighbor === undefined || neighbor === group ? 0 : separation / 2
}

function inward(direction: number): Point {
	return [
		{ x: 0, y: 1 },
		{ x: -1, y: 0 },
		{ x: 0, y: -1 },
		{ x: 1, y: 0 },
	][direction]!
}

// 把网格顶点转成像素坐标，并将渠道交界边向当前渠道内部缩进。
function offsetPoint(point: Point, edge: Edge, geometry: GridGeometry): Point {
	const normal = inward(edge.direction)
	return {
		x: geometry.originX + point.x * (geometry.cellWidth + geometry.gapX) + normal.x * edge.inset,
		y: geometry.originY + point.y * (geometry.cellHeight + geometry.gapY) + normal.y * edge.inset,
	}
}

// 直角顶点由入边和出边的偏移位置相交得出，避免共边间距造成斜切。
function offsetCorner(incoming: Edge, outgoing: Edge, geometry: GridGeometry): Point {
	const incomingPoint = offsetPoint(incoming.end, incoming, geometry)
	const outgoingPoint = offsetPoint(outgoing.start, outgoing, geometry)
	return {
		x: incoming.direction % 2 === 1 ? incomingPoint.x : outgoingPoint.x,
		y: incoming.direction % 2 === 0 ? incomingPoint.y : outgoingPoint.y,
	}
}

function traceLoop(
	first: Edge,
	remaining: Set<Edge>,
	outgoing: Map<string, Edge[]>,
	geometry: GridGeometry,
): string {
	// 沿边界逐条消费外露边，右转优先可以在对角接触处保留独立边界环。
	const loop: Edge[] = []
	let edge = first
	do {
		loop.push(edge)
		remaining.delete(edge)
		if (pointKey(edge.end) === pointKey(first.start)) break
		// 对角相接的顶点优先右转，让不同边界环保持分离。
		const turnOrder = [1, 0, 3, 2]
		const next = (outgoing.get(pointKey(edge.end)) ?? [])
			.filter((candidate) => remaining.has(candidate))
			.sort(
				(a, b) =>
					turnOrder.indexOf((a.direction - edge.direction + 4) % 4) -
					turnOrder.indexOf((b.direction - edge.direction + 4) % 4),
			)[0]
		if (!next) throw new Error('Grid outline must form a closed loop')
		edge = next
	} while (remaining.has(edge))

	// 先合并连续共线边，再计算拐角。邻居数量变化不会留下短台阶或重复拐点。
	const firstTurn = loop.findIndex(
		(current, index) =>
			current.direction !== loop[(index + loop.length - 1) % loop.length]!.direction,
	)
	const runs: Edge[] = []
	for (let index = 0; index < loop.length; index += 1) {
		const current = loop[(firstTurn + index) % loop.length]!
		const previous = runs.at(-1)
		if (previous?.direction === current.direction) {
			previous.end = current.end
			previous.inset = Math.max(previous.inset, current.inset)
		} else runs.push({ ...current })
	}
	// 每个共线段只保留转角端点，增加直边上的格子不会增加 SVG 拐点。
	const corners = runs.map((current, index) => {
		const next = runs[(index + 1) % runs.length]!
		return offsetCorner(current, next, geometry)
	})
	if (geometry.cornerRadius) {
		// 圆角长度受相邻边限制，窄凹口不会因固定半径而越过自身边界。
		const rounded = corners.map((corner, index) => {
			const previous = corners[(index + corners.length - 1) % corners.length]!
			const next = corners[(index + 1) % corners.length]!
			const before = Math.hypot(previous.x - corner.x, previous.y - corner.y)
			const after = Math.hypot(next.x - corner.x, next.y - corner.y)
			const radius = Math.min(geometry.cornerRadius!, before / 2, after / 2)
			return {
				corner,
				start: {
					x: corner.x + ((previous.x - corner.x) * radius) / before,
					y: corner.y + ((previous.y - corner.y) * radius) / before,
				},
				end: {
					x: corner.x + ((next.x - corner.x) * radius) / after,
					y: corner.y + ((next.y - corner.y) * radius) / after,
				},
			}
		})
		return (
			rounded
				.map(
					({ corner, start, end }, index) =>
						`${index === 0 ? 'M' : 'L'}${start.x} ${start.y} Q${corner.x} ${corner.y} ${end.x} ${end.y}`,
				)
				.join(' ') + ' Z'
		)
	}
	return (
		corners.map((point, index) => `${index === 0 ? 'M' : 'L'}${point.x} ${point.y}`).join(' ') +
		' Z'
	)
}

// 阶段一按渠道收集所有外露格边，隐藏同渠道内部共边。
// 阶段二按起点建邻接表并追踪闭合环，交界边分别向两侧缩进。
// 阶段三把每个渠道的外环和内环合并为 SVG 路径，保留其他渠道填入的凹口。
export function traceGridOutlines(
	cells: ReadonlyMap<string, number>,
	geometry: GridGeometry,
): GridOutline[] {
	const groups = new Map<number, Edge[]>()
	for (const [key, group] of cells) {
		const [row, col] = key.split(',').map(Number) as [number, number]
		const edges = groups.get(group) ?? []
		const neighbor = (r: number, c: number): number | undefined => cells.get(`${r},${c}`)
		const addEdge = (start: Point, end: Point, direction: number, adjacent: number | undefined) => {
			if (adjacent === group) return
			edges.push({ start, end, direction, inset: edgeInset(adjacent, group, geometry.separation) })
		}
		addEdge({ x: col, y: row }, { x: col + 1, y: row }, 0, neighbor(row - 1, col))
		addEdge({ x: col + 1, y: row }, { x: col + 1, y: row + 1 }, 1, neighbor(row, col + 1))
		addEdge({ x: col + 1, y: row + 1 }, { x: col, y: row + 1 }, 2, neighbor(row + 1, col))
		addEdge({ x: col, y: row + 1 }, { x: col, y: row }, 3, neighbor(row, col - 1))
		groups.set(group, edges)
	}

	return [...groups].map(([group, edges]) => {
		const outgoing = new Map<string, Edge[]>()
		for (const edge of edges) {
			const key = pointKey(edge.start)
			outgoing.set(key, [...(outgoing.get(key) ?? []), edge])
		}
		const remaining = new Set(edges)
		const paths: string[] = []
		while (remaining.size > 0)
			paths.push(traceLoop(remaining.values().next().value!, remaining, outgoing, geometry))
		return { group, path: paths.join(' ') }
	})
}
