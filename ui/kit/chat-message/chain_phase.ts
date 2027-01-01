// 工作记录头部的阶段：与点阵状态名对齐（dot-matrix 的 MatrixEffect）。
//   syncing   — 等待（请求已发出，当前尝试还没有任何内容到达；与点阵 syncing 同名）
//   thinking  — 思考中（当前尝试正在产出思考内容）
//   coding    — 调用工具（有一次工具正在运行）
//   writing   — 正文输出（正在流式输出正文）
// 不再用 running / tool / blocked 这些旧名：running 会和会话状态“运行中”撞车。
import type {
	ChatMessage,
	ChatReasoningPart,
	ChatTextPart,
	ChatToolPart,
} from './types.js'

export type ChainPhase = 'thinking' | 'coding' | 'writing' | 'syncing'
export type ChainPart = ChatReasoningPart | ChatToolPart | ChatTextPart

/** 当前尝试是否还没有产出任何内容（等待模型首包）。 */
export function isAwaitingModel(message: ChatMessage): boolean {
	if (message.status !== 'streaming') return false
	const last = message.parts.at(-1)
	if (!last) return true
	if (last.type === 'tool') return last.tool.status !== 'running'
	return last.attemptId === undefined
}

/** 消息状态 → 四种阶段之一。非 streaming 时点阵不显示，固定返回 writing。 */
export function chainPhaseOf(message: ChatMessage): ChainPhase {
	if (message.status !== 'streaming') return 'writing'
	const last = message.parts.at(-1)
	if (!last) return 'syncing'
	if (last.type === 'tool') return last.tool.status === 'running' ? 'coding' : 'syncing'
	if (last.type === 'reasoning') {
		// 带 attemptId 说明是当前尝试正在产出的思考；已提交的思考之后是在等下一次输出。
		return last.attemptId !== undefined ? 'thinking' : 'syncing'
	}
	// text / final：当前尝试的内容算正常输出；已提交的正文之后是在等新输出。
	return last.attemptId !== undefined ? 'writing' : 'syncing'
}

/** 第二行摘要里的条目是否仍是“进行中”：必须是最新片段，且仍属于当前尝试（工具则仍在运行）。 */
export function isChainPartActive(message: ChatMessage, part: ChainPart): boolean {
	if (message.status !== 'streaming') return false
	if (part !== message.parts.at(-1)) return false
	return part.type === 'tool' ? part.tool.status === 'running' : part.attemptId !== undefined
}
