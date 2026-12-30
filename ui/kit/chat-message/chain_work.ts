// 思考链的工作结构：把线性的过程片段按 goal / focus 分组。
//
// goal 工具的状态调用（set / update / focus_next / cancel / done / show / focus_extend）
// 既在工具列表里出现，也承担结构作用：set/update 改主线目标，focus_next 开启新的焦点组，
// cancel/done 收尾。这里只用纯函数解析这些调用并切组，渲染组件不再各自推导。
import type { ChatMessage, ChatToolCall } from './types.js'
import type { ChainPart } from './chain_phase.js'
import type { ActivityKind } from '$ui/icon/animated/activity/index.js'

export type GoalStatus = 'active' | 'done' | 'cancelled'
export type FocusStatus = 'active' | 'done' | 'superseded' | 'cancelled'
/** 活动指示类型：图标层的词汇，这里别名一份给业务侧引用。 */
export type ChainActivity = ActivityKind

export interface GoalState {
	title: string
	brief: string
	status: GoalStatus
}

export interface ChainFocusGroup {
	id: string
	/** 焦点组的类型：首个焦点之前的片段是准备组（intro），其余是真正的 focus。 */
	kind: 'focus' | 'intro'
	title: string
	brief: string
	status: FocusStatus
	parts: ChainPart[]
}

export interface ChainWork {
	goal: GoalState | null
	groups: ChainFocusGroup[]
}

export interface GoalCommand {
	action: string
	title?: string
	brief?: string
	count?: number
}

/** 工具参数：实时流是 JSON 文本，历史投影是后端整理的 `key: value` 逐行文本。 */
export function parseToolArgs(input: string | undefined): Record<string, unknown> | null {
	const text = input?.trim()
	if (!text) return null
	if (text.startsWith('{')) {
		try {
			const value: unknown = JSON.parse(text)
			return value && typeof value === 'object' && !Array.isArray(value)
				? (value as Record<string, unknown>)
				: null
		} catch {
			return null
		}
	}
	const out: Record<string, unknown> = {}
	for (const line of text.split('\n')) {
		const index = line.indexOf(':')
		if (index <= 0) continue
		const key = line.slice(0, index).trim()
		const raw = line.slice(index + 1).trim()
		if (!key) continue
		if (raw === 'true') out[key] = true
		else if (raw === 'false') out[key] = false
		else if (/^-?\d+$/.test(raw)) out[key] = Number(raw)
		else out[key] = raw
	}
	return Object.keys(out).length > 0 ? out : null
}

/** 一次 goal 工具调用解析成结构化命令；不是 goal 或没有 action 返回 null。 */
export function goalCommandOf(tool: ChatToolCall): GoalCommand | null {
	if (tool.name !== 'goal') return null
	const args = parseToolArgs(tool.input)
	if (!args) return null
	const action = args.action
	if (typeof action !== 'string' || !action) return null
	const command: GoalCommand = { action }
	if (typeof args.title === 'string') command.title = args.title
	if (typeof args.brief === 'string') command.brief = args.brief
	if (typeof args.count === 'number') command.count = args.count
	return command
}

/** 工具条目是否参与「工具调用次数」统计：goal 是任务状态管理，不算工作工具。 */
export function isCountedTool(part: ChainPart): part is Extract<ChainPart, { type: 'tool' }> {
	return part.type === 'tool' && part.tool.name !== 'goal'
}

export interface ChainPartCounts {
	reasoning: number
	tools: number
	failedTools: number
}

/** 一组片段的计数：思考块、工作工具调用、失败的工作工具调用。 */
export function countChainParts(parts: readonly ChainPart[]): ChainPartCounts {
	let reasoning = 0
	let tools = 0
	let failedTools = 0
	for (const part of parts) {
		if (part.type === 'reasoning') reasoning += 1
		else if (isCountedTool(part)) {
			tools += 1
			if (part.tool.status === 'failed') failedTools += 1
		}
	}
	return { reasoning, tools, failedTools }
}

function isFinished(status: ChatMessage['status']): boolean {
	return status !== 'streaming'
}

function closeActive(group: ChainFocusGroup | null, status: ChatMessage['status']): void {
	if (!group || group.status !== 'active') return
	if (!isFinished(status)) return
	group.status = status === 'stopped' || status === 'error' ? 'cancelled' : 'done'
}

/** 把消息片段切分成 goal + focus 组。纯函数，不改输入数组里的对象。 */
export function buildChainWork(
	parts: readonly ChainPart[],
	status: ChatMessage['status'] = 'streaming',
): ChainWork {
	let goal: GoalState | null = null
	const groups: ChainFocusGroup[] = []
	let current: ChainFocusGroup | null = null
	let focusSeq = 0
	let introSeq = 0

	const ensureGroup = (): ChainFocusGroup => {
		if (current) return current
		current = {
			id: `intro-${++introSeq}`,
			kind: 'intro',
			title: '',
			brief: '',
			status: 'active',
			parts: [],
		}
		groups.push(current)
		return current
	}

	for (const part of parts) {
		if (part.type === 'tool' && part.tool.name === 'goal') {
			const command = goalCommandOf(part.tool)
			switch (command?.action) {
				case 'set': {
					goal = { title: command.title ?? '', brief: command.brief ?? '', status: 'active' }
					continue
				}
				case 'update': {
					if (!goal) {
						goal = { title: command.title ?? '', brief: command.brief ?? '', status: 'active' }
					} else {
						if (command.title) goal.title = command.title
						if (command.brief !== undefined) goal.brief = command.brief
					}
					continue
				}
				case 'focus_next': {
					if (current) {
						if (current.status === 'active') current.status = 'superseded'
						if (current.kind === 'intro' && current.parts.length === 0) {
							groups.pop()
						}
					}
					current = {
						id: `focus-${++focusSeq}`,
						kind: 'focus',
						title: command.title?.trim() || '',
						brief: command.brief ?? '',
						status: 'active',
						parts: [],
					}
					groups.push(current)
					continue
				}
				case 'cancel': {
					const group = ensureGroup()
					if (goal) goal.status = 'cancelled'
					if (group.status === 'active') group.status = 'cancelled'
					group.parts.push(part)
					continue
				}
				case 'done': {
					const group = ensureGroup()
					if (goal) goal.status = 'done'
					if (group.status === 'active') group.status = 'done'
					group.parts.push(part)
					continue
				}
				default:
					// focus_extend / show 等状态查询：作为普通条目留在当前焦点组里。
					ensureGroup().parts.push(part)
					continue
			}
		}
		ensureGroup().parts.push(part)
	}

	for (const group of groups) closeActive(group, status)

	return { goal, groups }
}

/** 头部统计：只统计工作工具与思考；goal 状态调用不计入工具次数。 */
export function chainWorkCounts(work: ChainWork): ChainPartCounts & { focuses: number } {
	const total: ChainPartCounts & { focuses: number } = {
		reasoning: 0,
		tools: 0,
		failedTools: 0,
		focuses: 0,
	}
	for (const group of work.groups) {
		const counts = countChainParts(group.parts)
		total.reasoning += counts.reasoning
		total.tools += counts.tools
		total.failedTools += counts.failedTools
		if (group.kind === 'focus') total.focuses += 1
	}
	return total
}

/** 当前（最后）一个正在进行或最近结束的焦点组。 */
export function latestFocus(work: ChainWork): ChainFocusGroup | null {
	for (let index = work.groups.length - 1; index >= 0; index -= 1) {
		const group = work.groups[index]
		if (group && group.kind === 'focus') return group
	}
	return null
}

/** 正在进行的焦点组：流式期间状态为 active 的最后一个焦点组。 */
export function activeFocus(work: ChainWork): ChainFocusGroup | null {
	for (let index = work.groups.length - 1; index >= 0; index -= 1) {
		const group = work.groups[index]
		if (group && group.kind === 'focus' && group.status === 'active') return group
	}
	return null
}

/** 一个片段对应的活动指示动画：搜索→雷达，写操作/正文→书写线条，其余编码类→尖括号。 */
export function activityOfPart(part: ChainPart | undefined): ChainActivity | null {
	if (!part || part.type === 'reasoning') return null
	if (part.type === 'text') return 'writing'
	switch (part.tool.kind) {
		case 'search':
			return 'searching'
		case 'edit':
			return 'coding'
		case 'execute':
			return 'coding'
		case 'read':
			return 'coding'
		default:
			return null
	}
}

/** 焦点组当前的活动动画：只有处于运行中的组才显示。 */
export function activityOfGroup(group: ChainFocusGroup): ChainActivity | null {
	if (group.status !== 'active') return null
	return activityOfPart(group.parts.at(-1))
}
