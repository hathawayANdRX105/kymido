// 纯函数层：构造消息、折叠流事件、收尾状态、重建历史消息。
// 无请求，无响应式状态。
// 由 hooks.svelte.ts 调用并写回页面状态。
import type { ChatMessageState as ChatMessage, ChatStatus } from '$kit/chat-message/index.js'
import { channelModelConfig, type ChannelModel, type HarnessModelView } from '$api'
import type {
	ChatStreamEvent,
	HarnessHistoryMessage,
	HarnessSessionStatus,
	HarnessSessionSummary,
	ThinkingLevel,
} from '$api'

// ── 消息构造 ─────────────────────────────────────────────

let sequence = 0

export function nextMessageId(role: ChatMessage['role']): string {
	sequence += 1
	return `${role}-${Date.now().toString(36)}-${sequence.toString(36)}`
}

export function createUserMessage(text: string): ChatMessage {
	return {
		id: nextMessageId('user'),
		role: 'user',
		text,
		parts: [],
		status: 'done',
	}
}

export function createAssistantMessage(): ChatMessage {
	return {
		id: nextMessageId('assistant'),
		role: 'assistant',
		text: '',
		parts: [],
		status: 'streaming',
	}
}

// ── 流事件折叠 ───────────────────────────────────────────

/** 把当前完整模型尝试映射到有序消息片段。 */
export function applyStreamEvent(message: ChatMessage, event: ChatStreamEvent): ChatMessage {
	switch (event.type) {
		case 'text': {
			const last = message.parts.at(-1)
			// 历史条目各自成段（带 seq）；只有实时流同 attempt 的增量才拼接到上一段。
			const merge = last?.type === 'text' && last.attemptId === event.attempt_id && event.seq === undefined
			const part = merge
				? { ...last, text: last.text + event.text }
				: {
						id: nextMessageId('assistant'),
						type: 'text' as const,
						text: event.text,
						attemptId: event.attempt_id,
						seq: event.seq,
						preview: event.preview,
						chars: event.text_chars,
					}
			const parts = merge ? [...message.parts.slice(0, -1), part] : [...message.parts, part]
			return { ...message, text: message.text + event.text, parts }
		}
		case 'final': {
			const last = message.parts.at(-1)
			const part =
				last?.type === 'final' && last.attemptId === event.attempt_id
					? { ...last, text: last.text + event.text }
					: {
							id: nextMessageId('assistant'),
							type: 'final' as const,
							text: event.text,
							attemptId: event.attempt_id,
						}
			const parts =
				last?.type === 'final' && last.attemptId === event.attempt_id
					? [...message.parts.slice(0, -1), part]
					: [...message.parts, part]
			return { ...message, text: message.text + event.text, parts }
		}
		case 'reasoning': {
			const last = message.parts.at(-1)
			const merge =
				last?.type === 'reasoning' && last.attemptId === event.attempt_id && event.seq === undefined
			const part = merge
				? { ...last, text: last.text + event.text }
				: {
						id: nextMessageId('assistant'),
						type: 'reasoning' as const,
						text: event.text,
						attemptId: event.attempt_id,
						seq: event.seq,
						preview: event.preview,
						chars: event.text_chars,
						tokens: event.text_tokens,
					}
			const parts = merge ? [...message.parts.slice(0, -1), part] : [...message.parts, part]
			return { ...message, parts }
		}
		case 'response_start':
			return {
				...message,
				parts: message.parts.map((part) => {
					if (part.type === 'tool' || part.attemptId === undefined) return part
					const { attemptId: _attemptId, ...committed } = part
					return committed
				}),
			}
		case 'response_reset': {
			const parts = message.parts.filter(
				(part) => part.type === 'tool' || part.attemptId !== event.attempt_id,
			)
			return {
				...message,
				text: parts
					.filter((part) => part.type === 'text' || part.type === 'final')
					.map((part) => part.text)
					.join(''),
				parts,
			}
		}
		case 'tool_start': {
			const existingIndex = message.parts.findIndex(
				(part) => part.type === 'tool' && part.tool.id === event.id,
			)
			const existing = existingIndex < 0 ? undefined : message.parts[existingIndex]
			const part = {
				id: existing?.id ?? nextMessageId('assistant'),
				type: 'tool' as const,
				tool: {
					id: event.id,
					name: event.name,
					kind: event.kind,
					title: event.title,
					status: 'running' as const,
					input: event.input,
					inputLines: event.input_lines,
					inputChars: event.input_chars,
					seq: event.seq,
				},
			}
			const parts = [...message.parts]
			if (existingIndex < 0) parts.push(part)
			else parts[existingIndex] = part
			return { ...message, parts }
		}
		case 'tool_end':
			return {
				...message,
				parts: message.parts.map((part) =>
					part.type === 'tool' && part.tool.id === event.id
						? {
								...part,
								tool: {
									...part.tool,
									status: event.status,
									output: event.output ?? part.tool.output,
									outputLines: event.output_lines ?? part.tool.outputLines,
									outputChars: event.output_chars ?? part.tool.outputChars,
								},
							}
						: part,
				),
			}
		case 'error':
			return { ...message, status: 'error', error: event.message }
	}
}

// ── 回合收尾 ─────────────────────────────────────────────

/** 终局时同 attempt 的 text 与 final 是同一响应，避免流式 text 与落盘 final 双渲染。 */
function dropTextBeforeFinal(parts: ChatMessage['parts']): ChatMessage['parts'] {
	const finalIndex = parts.findIndex((part) => part.type === 'final' && part.text.trim().length > 0)
	if (finalIndex <= 0) return parts
	const final = parts[finalIndex]
	if (final.type !== 'final') return parts
	// 历史回放用占位 attempt 0 与流式 >=1 区分：仅流式同 attempt 去重。
	if (final.attemptId === undefined || final.attemptId === 0) return parts
	const kept = parts
		.slice(0, finalIndex)
		.filter((part) => part.type !== 'text' || part.attemptId !== final.attemptId)
	if (kept.length === finalIndex) return parts
	return [...kept, ...parts.slice(finalIndex)]
}

/** 报告至少要有可读字符；只有标点或空白（例如占位符 "..."）不算有效内容。 */
export function hasReadableText(text: string): boolean {
	return /[\p{L}\p{N}]/u.test(text)
}

export function finishMessage(
	message: ChatMessage,
	status: ChatStatus,
	error?: string,
	elapsedMs?: number,
): ChatMessage {
	const deduped =
		status === 'done' &&
		message.parts.some((part) => part.type === 'final' && hasReadableText(part.text))
			? dropTextBeforeFinal(message.parts)
			: message.parts
	const committed: ChatMessage['parts'] = deduped
		.map((part) => {
			if (part.type === 'tool') {
				// complete_task 是终止回执，落盘 status 即使缺失也归一为 completed。
				if (part.tool.kind === 'completion' || part.tool.name === 'complete_task')
					return { ...part, tool: { ...part.tool, status: 'completed' as const } }
				return part.tool.status === 'running'
					? { ...part, tool: { ...part.tool, status: 'failed' as const } }
					: part
			}
			if (part.attemptId === undefined) return part
			const { attemptId: _attemptId, ...rest } = part
			return rest
		})
		// 占位 final 不进入展示；有真实正文时由正文兜底。
		.filter((part) => part.type !== 'final' || hasReadableText(part.text))
	return {
		...message,
		status,
		error: error ?? message.error,
		elapsedMs: elapsedMs ?? message.elapsedMs,
		parts: committed,
		text: committed
			.filter((part) => part.type === 'text' || part.type === 'final')
			.map((part) => part.text)
			.join(''),
	}
}

export function hasNonEmptyFinal(message: ChatMessage): boolean {
	return message.parts.some((part) => part.type === 'final' && hasReadableText(part.text))
}


// ── 历史重建 ─────────────────────────────────────────────

/** 按持久化记录重建助手消息，并用 turn_end 恢复真实终态。 */
export function messagesFromHistory(history: HarnessHistoryMessage[]): ChatMessage[] {
	const messages: ChatMessage[] = []
	let current: ChatMessage | null = null
	let currentIndex = -1
	let previousAssistantText: string | null = null
	let previousAssistantChars: number | undefined

	const startAssistant = (): ChatMessage => {
		currentIndex = messages.length
		const message: ChatMessage = { ...createAssistantMessage(), status: 'done' }
		messages.push(message)
		current = message
		return message
	}
	const updateCurrent = (event: ChatStreamEvent): void => {
		const message = current ?? startAssistant()
		current = applyStreamEvent(message, event)
		messages[currentIndex] = current
	}

	for (const entry of history) {
		// 同一回答被重复落盘时只取第一条；其他记录打断相邻关系。
		// 预览态下 text 可能相同，用全文长度一起区分。
		if (entry.kind === 'assistant') {
			if (entry.text === previousAssistantText && entry.textChars === previousAssistantChars) continue
			previousAssistantText = entry.text
			previousAssistantChars = entry.textChars
		} else {
			previousAssistantText = null
			previousAssistantChars = undefined
		}
		switch (entry.kind) {
			case 'input': {
				current = null
				currentIndex = -1
				const message = createUserMessage(entry.text)
				message.seq = entry.seq
				message.parentSeq = entry.parentSeq ?? null
				if (entry.version) message.version = entry.version
				messages.push(message)
				break
			}
			case 'assistant':
			case 'reasoning':
				updateCurrent({
					type: entry.kind === 'assistant' ? 'text' : 'reasoning',
					text: entry.text,
					attempt_id: 0,
					seq: entry.seq,
					preview: entry.preview,
					text_chars: entry.textChars,
					text_tokens: entry.textTokens,
				})
				break
			case 'final':
				updateCurrent({
					type: 'final',
					text: entry.text,
					attempt_id: 0,
				})
				break
			case 'tool_call':
				updateCurrent({
					type: 'tool_start',
					id: entry.toolCallId ?? `hist-${entry.seq}`,
					name: entry.toolName ?? 'other',
					kind: entry.toolKind ?? 'other',
					title: entry.toolTitle ?? entry.toolName ?? 'tool',
					input: entry.toolInput,
					seq: entry.seq,
					input_lines: entry.toolInputLines,
					input_chars: entry.toolInputChars,
				})
				break
			case 'tool_result':
				if (!current) break
				updateCurrent({
					type: 'tool_end',
					id: entry.toolCallId ?? '',
					status: entry.toolFailed ? 'failed' : 'completed',
					output: entry.toolOutput,
					output_lines: entry.toolOutputLines,
					output_chars: entry.toolOutputChars,
				})
				break
			case 'turn_end': {
				const message = current ?? startAssistant()
				const status: ChatStatus =
					entry.stopReason === 'cancelled'
						? 'stopped'
						: entry.stopReason === 'max_turn_requests'
							? 'max_iters'
							: entry.stopReason === 'final_missing'
								? 'final_missing'
								: entry.stopReason === 'failed'
									? 'error'
									: 'done'
				current = finishMessage(
					message,
					status,
					entry.stopReason === 'failed' ? entry.error : undefined,
					entry.elapsedMs,
				)
				messages[currentIndex] = current
				break
			}
		}
	}
	return messages.map((message) => {
		if (message.role !== 'assistant') return message
		// 历史里同一回答可能被重复落盘；只合并相邻且完全相同的 text 段（预览态下比全文长度）。
		const parts = message.parts.filter((part, index) => {
			const previous = message.parts[index - 1]
			return !(
				part.type === 'text' &&
				previous?.type === 'text' &&
				previous.text === part.text &&
				previous.chars === part.chars
			)
		})
		return finishMessage({ ...message, parts }, message.status)
	})
}

// ── 展示格式化 ───────────────────────────────────────────

/** 目录路径只保留最后一段，用于顶栏与输入区展示。 */
export function dirLabel(cwd: string): string {
	const trimmed = cwd.replace(/\/+$/, '')
	if (!trimmed) return '/'
	const idx = trimmed.lastIndexOf('/')
	return idx >= 0 ? trimmed.slice(idx + 1) : trimmed
}

/** 上下文窗口的紧凑显示：1m / 128k。 */
export function contextLabel(value: number): string {
	if (value >= 1_000_000) return `${Number((value / 1_000_000).toFixed(2))}m`
	return `${Number((value / 1000).toFixed(2))}k`
}

/** Archive membership overrides status; active rows display the backend lifecycle state unchanged. */
export function sessionRowStatus(
	status: HarnessSessionStatus,
	archived: boolean,
): HarnessSessionStatus {
	return archived ? 'archived' : status
}

/** 会话列表的经过时间：不足一天用 5m / 1h24m，超过一天只显示天数。 */
/** 会话列表的经过时间：只显示最高单位的数值与单位（33m / 1h / 2d）。 */
export function formatSessionAge(ms: number | null, now = Date.now()): string {
	if (!ms) return ''
	const minutes = Math.max(0, Math.floor((now - ms) / 60_000))
	if (minutes < 60) return `${minutes}m`
	const hours = Math.floor(minutes / 60)
	if (hours < 24) return `${hours}h`
	return `${Math.floor(hours / 24)}d`
}

// ── 会话树：目录拆分 ─────────────────────────────────────

/** 目录拆分段：key 用于折叠状态，label 是目录名，sessions 保持后端最近活动顺序。 */
export interface SessionTreeGroup {
	key: string
	label: string
	sessions: HarnessSessionSummary[]
}

/**
 * 按 git 仓库根拆分会话；不在仓库里时退回完整工作目录。
 *
 * 输入顺序就是后端返回的“置顶优先 + 最近活动倒序”顺序：
 * 组按首个会话出现的位置排列，组内不再重排，因此新建或刚更新的会话始终靠前。
 */
export function splitSessionsByDirectory(
	list: readonly HarnessSessionSummary[],
): SessionTreeGroup[] {
	const groups = new Map<string, SessionTreeGroup>()
	for (const session of list) {
		const key = session.repo_root ?? session.cwd
		const group = groups.get(key)
		if (group) group.sessions.push(session)
		else groups.set(key, { key, label: dirLabel(key), sessions: [session] })
	}
	return [...groups.values()]
}

// ── 模型思考档位 ─────────────────────────────────────────

/** 思考程度由弱到强的固定顺序；用于排序与档位收敛。 */
export const thinkingLevels: ThinkingLevel[] = [
	'off',
	'low',
	'medium',
	'high',
	'xhigh',
	'max',
	'ultra',
]

/** 模型菜单可选的思考档位：由弱到强，不含 ultra。 */
export const selectableThinkingLevels: ThinkingLevel[] = ['off', 'low', 'medium', 'high', 'xhigh', 'max']

/** 默认思考程度：max。 */
export const DEFAULT_THINKING: ThinkingLevel = 'max'

/** 只保留已知档位并按由弱到强排序。 */
export function sortEfforts(efforts: readonly ThinkingLevel[]): ThinkingLevel[] {
	return thinkingLevels.filter((level) => efforts.includes(level))
}

/** 模型可选的思考档位：声明了 effort 时只用声明的（剔除 ultra），没声明时允许全部可选档位。 */
export function effortsForModel(efforts: readonly ThinkingLevel[]): ThinkingLevel[] {
	const declared = sortEfforts(efforts).filter((level) => level !== 'ultra')
	return declared.length > 0 ? declared : [...selectableThinkingLevels]
}

/** 把思考程度收敛到模型支持的档位：未支持的取最高可选档（默认 max）。 */
export function effectiveThinking(
	efforts: readonly ThinkingLevel[],
	current: ThinkingLevel,
): ThinkingLevel {
	const supported = effortsForModel(efforts)
	return supported.includes(current) ? current : supported[supported.length - 1]
}

/** 渠道模型条目里声明的思考档位：只保留可选档位（不含 ultra）。 */
export function effortsFromConfig(efforts: readonly string[] | undefined): ThinkingLevel[] {
	if (!efforts || efforts.length === 0) return []
	return selectableThinkingLevels.filter((level) => efforts.includes(level))
}

/** 渠道模型条目（channel.models JSON）→ 模型视图的配置字段。 */
export function modelConfigFields(
	entry: ChannelModel,
): Pick<HarnessModelView, 'context_window' | 'output_max' | 'efforts' | 'supports_vision'> {
	const config = channelModelConfig(entry)
	return {
		context_window: config.context_window ?? 0,
		output_max: config.output_max ?? 0,
		efforts: effortsFromConfig(config.efforts),
		supports_vision: config.capabilities?.includes('vision') ?? false,
	}
}

// ── 上下文用量估算 ───────────────────────────────────────

/** 上下文用量分项；当前由消息文本估算，ACP 上报真实 usage 后可原样替换。 */
export interface ContextUsage {
	inputTokens: number
	outputTokens: number
	reasoningTokens: number
}

/** 粗略 token 估算：约 4 个字符 1 token；历史预览只有首行时用后端给的全文长度。 */
export function estimateUsage(messages: readonly ChatMessage[]): ContextUsage {
	const cost = (text: string | undefined, chars?: number): number => {
		const length = chars ?? text?.length ?? 0
		return length > 0 ? Math.ceil(length / 4) : 0
	}
	let inputTokens = 0
	let outputTokens = 0
	let reasoningTokens = 0
	for (const message of messages) {
		if (message.role === 'user') {
			inputTokens += cost(message.text)
			continue
		}
		for (const part of message.parts) {
			if (part.type === 'text' || part.type === 'final') outputTokens += cost(part.text, part.type === 'text' ? part.chars : undefined)
			else if (part.type === 'reasoning') reasoningTokens += cost(part.text, part.chars)
			else {
				outputTokens += cost(part.tool.input, part.tool.inputChars)
				outputTokens += cost(part.tool.output, part.tool.outputChars)
			}
		}
		if (message.parts.length === 0) outputTokens += cost(message.text)
	}
	return { inputTokens, outputTokens, reasoningTokens }
}

/** token 数的紧凑显示（1.2k、3.4m）。 */
export function compactTokens(value: number): string {
	return new Intl.NumberFormat('en-US', { notation: 'compact' }).format(value)
}
