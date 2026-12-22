// 模型菜单顶部 tab 的横向拖拽判定。
//
// 三页（模型 / 渠道 / combo）并排在一条轨道上：松手时按距离或甩动速度决定
// 停在原页还是翻到相邻页；越出两端静止位时给橡皮筋阻尼。

export type ModelTab = 'models' | 'channels' | 'combo'
export const MODEL_TABS: readonly ModelTab[] = ['models', 'channels', 'combo']

/** tab 栏右侧加号对应的新建动作；模型 tab 只做聚合，没有新建。 */
export type ModelTabAddAction = 'channel' | 'combo' | null
export function addActionForTab(tab: ModelTab): ModelTabAddAction {
	if (tab === 'channels') return 'channel'
	if (tab === 'combo') return 'combo'
	return null
}

const OVERDRAG_PX = 90
const SNAP_RATIO = 0.26
const FLICK_MIN = 0.5
const FLICK_MIN_TRAVEL = 24
const FLICK_IDLE_CUTOFF_MS = 120

/** 拖动中的横向位移：页内 1:1，越过两端静止位后收益递减。 */
export function tabDragOffset(baseIndex: number, dx: number, width: number): number {
	if (width <= 0) return 0
	const atStart = baseIndex <= 0 && dx > 0
	const atEnd = baseIndex >= MODEL_TABS.length - 1 && dx < 0
	if (atStart || atEnd) {
		const distance = Math.abs(dx)
		const resisted = (OVERDRAG_PX * distance) / (distance + OVERDRAG_PX)
		return Math.sign(dx) * resisted
	}
	return Math.max(-width, Math.min(width, dx))
}

/** 松手后的目标页序号：慢拖看是否越过 SNAP_RATIO，快甩还要走过一小段才算。 */
export function resolveTabTarget(
	baseIndex: number,
	offset: number,
	width: number,
	velocity: number,
	idleMs: number,
): number {
	const decay = idleMs > FLICK_IDLE_CUTOFF_MS ? 0 : 1 - idleMs / FLICK_IDLE_CUTOFF_MS
	const projected = velocity * decay
	const traveled = Math.abs(offset)
	const flick = Math.abs(projected) >= FLICK_MIN && traveled >= FLICK_MIN_TRAVEL
	let delta = 0
	if (flick) {
		delta = projected < 0 ? 1 : -1
	} else if (width > 0 && traveled >= width * SNAP_RATIO) {
		delta = offset < 0 ? 1 : -1
	}
	return Math.min(MODEL_TABS.length - 1, Math.max(0, baseIndex + delta))
}
