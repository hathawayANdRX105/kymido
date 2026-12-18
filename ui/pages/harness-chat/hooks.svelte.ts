// 页面状态层：按会话隔离的消息列表、后台流式传输生命周期与取消。
//
// 切换会话不会取消正在后台运行的 turn：每个会话独立持有自己的消息列表、
// running/error 状态与 AbortController。切走后再切回同一会话时，会直接
// 恢复其当前内存态（含仍在流式输出的思考/工具/正文），无需重新拉取或打断它。
import type { ChatMessageState as ChatMessage, ChatStatus } from '$kit/chat-message/index.js'
import {
	applyStreamEvent,
	hasNonEmptyFinal,
	createAssistantMessage,
	createUserMessage,
	effectiveThinking,
	finishMessage,
	messagesFromHistory,
	sortEfforts,
} from './view_model.js'
import type { ChatStreamEvent, ChatTransport, HarnessHistoryMessage } from '$api'
import { HarnessTransport, harnessHistory, onSessionCleared } from '$api'
import { harnessModelState } from './model_state.svelte.js'
import { t } from '$i18n/index.svelte.js'

interface SessionRunState {
	messages: ChatMessage[]
	running: boolean
	avgTps: number
	tpsSamples: number[]
	error: string | null
	abort: AbortController | null
	loadSeq: number
	loading: boolean
	loaded: boolean
}

function emptyRunState(): SessionRunState {
	return {
		messages: [],
		running: false,
		avgTps: 0,
		tpsSamples: [],
		error: null,
		loading: false,
		abort: null,
		loadSeq: 0,
		loaded: false,
	}
}

export class HarnessChatStore {
	messages = $state<ChatMessage[]>([])
	running = $state(false)
	avgTps = $state(0)
	loading = $state(false)
	error = $state<string | null>(null)
	activeSessionId: string | null = null
	private generation = 0

	private readonly createTransport: () => ChatTransport
	private readonly fetchHistory: (sessionId: string) => Promise<HarnessHistoryMessage[]>
	private readonly sessions = new Map<string, SessionRunState>()
	private readonly transports = new Map<string, ChatTransport>()

	constructor(
		transportOrFactory: ChatTransport | (() => ChatTransport),
		fetchHistory: (sessionId: string) => Promise<HarnessHistoryMessage[]> = harnessHistory,
	) {
		this.createTransport =
			typeof transportOrFactory === 'function' ? transportOrFactory : () => transportOrFactory
		this.fetchHistory = fetchHistory
	}
	private getOrCreateState(sessionId: string): SessionRunState {
		let state = this.sessions.get(sessionId)
		if (!state) {
			state = emptyRunState()
			this.sessions.set(sessionId, state)
		}
		return state
	}

	private getOrCreateTransport(sessionId: string, cwd: string): ChatTransport {
		let transport = this.transports.get(sessionId)
		if (!transport) {
			transport = this.createTransport()
			this.transports.set(sessionId, transport)
		}
		transport.setSession?.(sessionId, cwd)
		// 选择随每次发送带上；设置面板可能刚改过，不能只在建连时取一次。
		if (transport instanceof HarnessTransport) {
			// 与 combo 展示一致：没有显式选择时使用 current 的回落模型。
			const current = harnessModelState.current
			transport.selection = current
				? {
					model: current.model.model,
					thinking: effectiveThinking(
						sortEfforts(current.model.efforts),
						harnessModelState.selected.thinking,
					),
					context_window: current.model.context_window,
					}
				: null
		}
		return transport
	}

	private syncVisible(sessionId: string): void {
		if (this.activeSessionId !== sessionId) return
		const state = this.getOrCreateState(sessionId)
		this.messages = state.messages
		this.running = state.running
		this.avgTps = state.avgTps
		this.error = state.error
		this.loading = state.loading
	}

	/** 切换到新建草稿态：不取消任何后台运行中的会话，只把当前视图清空。 */
	clearView(): void {
		this.activeSessionId = null
		this.messages = []
		this.running = false
		this.error = null
		this.loading = false
	}

	/** 切换到目标会话。若该会话正在后台运行或已缓存，直接展示其状态；否则从后端加载历史。 */
	async load(sessionId: string): Promise<void> {
		this.activeSessionId = sessionId
		const state = this.getOrCreateState(sessionId)
		this.syncVisible(sessionId)

		if (state.running || state.loaded || state.loading) return

		const seq = ++state.loadSeq
		state.loading = true
		this.syncVisible(sessionId)
		try {
			const history = await this.fetchHistory(sessionId)
			if (seq !== state.loadSeq) return
			if (!state.running) {
				state.messages = messagesFromHistory(history)
				state.loaded = true
			}
		} catch (error) {
			if (seq !== state.loadSeq) return
			state.error = error instanceof Error ? error.message : String(error)
		} finally {
			if (seq === state.loadSeq) {
				state.loading = false
				this.syncVisible(sessionId)
			}
		}
	}

	async send(
		text: string,
		sessionId: string,
		cwd: string,
		onComplete?: (stopReason: string) => void,
	): Promise<void> {
		const input = text.trim()
		if (!input) return
		const state = this.getOrCreateState(sessionId)
		if (state.running) {
			state.error = t('chat.turn_busy')
			this.syncVisible(sessionId)
			return
		}

		this.activeSessionId = sessionId
		const transport = this.getOrCreateTransport(sessionId, cwd)
		const assistant = createAssistantMessage()
		state.messages = [...state.messages, createUserMessage(input), assistant]
		state.error = null
		state.running = true
		state.loaded = true
		++state.loadSeq
		this.syncVisible(sessionId)
		const generation = this.generation

		const controller = new AbortController()
		state.abort = controller
		const startedAt = performance.now()

		let finalReason = 'failed'
		try {
			const reason = await transport.send(input, controller.signal, (event) => {
				if (generation === this.generation) this.apply(sessionId, assistant.id, event)
			})
			finalReason = reason
			const elapsedMs = await this.loadPersistedElapsed(sessionId)
			const reply = state.messages.find((message) => message.id === assistant.id)
			if (reason === 'end_turn' && (!reply || !hasNonEmptyFinal(reply))) {
				finalReason = 'final_missing'
				this.finish(sessionId, assistant.id, 'final_missing', undefined, elapsedMs)
			} else if (reason === 'failed') {
				this.fail(sessionId, assistant.id, t('chat.turn_failed'), elapsedMs)
			} else {
				const status: ChatStatus =
					reason === 'cancelled'
						? 'stopped'
						: reason === 'max_turn_requests'
							? 'max_iters'
							: reason === 'final_missing'
								? 'final_missing'
								: 'done'
				this.finish(sessionId, assistant.id, status, undefined, elapsedMs)
			}
		} catch (error) {
			if (controller.signal.aborted) {
				finalReason = 'cancelled'
				this.finish(sessionId, assistant.id, 'stopped')
				void this.patchPersistedElapsed(sessionId, assistant.id, 'stopped')
			} else {
				const message = error instanceof Error ? error.message : String(error)
				state.error = message
				this.fail(sessionId, assistant.id, message)
			}
		} finally {
			if (state.abort === controller) state.abort = null
			const elapsed = (performance.now() - startedAt) / 1000
			const reply = state.messages.find((message) => message.id === assistant.id)
			const tokens = Math.ceil((reply?.text.length ?? 0) / 4)
			if (tokens > 0 && elapsed > 0.3) {
				state.tpsSamples.push(tokens / elapsed)
				state.avgTps =
					state.tpsSamples.reduce((sum, value) => sum + value, 0) / state.tpsSamples.length
			}
			state.running = false
			this.syncVisible(sessionId)
			if (generation === this.generation) onComplete?.(finalReason)
		}
	}

	cancel(sessionId: string | null = this.activeSessionId): void {
		if (!sessionId) return
		const state = this.sessions.get(sessionId)
		if (!state) return
		const transport = this.transports.get(sessionId)
		void transport?.cancel?.()
		state.abort?.abort()
		state.abort = null
		state.running = false
		const last = state.messages.at(-1)
		if (last?.role === 'assistant' && last.status === 'streaming') {
			this.replace(sessionId, last.id, finishMessage(last, 'stopped'))
			void this.patchPersistedElapsed(sessionId, last.id, 'stopped')
		} else {
			this.syncVisible(sessionId)
		}
	}

	reset(): void {
		this.generation += 1
		for (const [sessionId, state] of this.sessions) {
			if (state.running) void this.transports.get(sessionId)?.cancel?.()
			state.abort?.abort()
			state.abort = null
			state.loadSeq += 1
		}
		this.sessions.clear()
		this.transports.clear()
		this.activeSessionId = null
		this.messages = []
		this.running = false
		this.error = null
	}
	private apply(sessionId: string, id: string, event: ChatStreamEvent): void {
		const state = this.sessions.get(sessionId)
		if (!state) return
		const current = state.messages.find((message) => message.id === id)
		if (!current) return
		this.replace(sessionId, id, applyStreamEvent(current, event))
	}

	private finish(sessionId: string, id: string, status: ChatStatus, error?: string, elapsedMs?: number): void {
		const state = this.sessions.get(sessionId)
		if (!state) return
		const current = state.messages.find((message) => message.id === id)
		if (current) this.replace(sessionId, id, finishMessage(current, status, error, elapsedMs))
	}

	private fail(sessionId: string, id: string, message: string, elapsedMs?: number): void {
		const state = this.sessions.get(sessionId)
		if (!state) return
		const current = state.messages.find((entry) => entry.id === id)
		if (current) this.replace(sessionId, id, finishMessage(current, 'error', message, elapsedMs))
	}

	private async patchPersistedElapsed(sessionId: string, id: string, status: ChatStatus): Promise<void> {
		const elapsedMs = await this.loadPersistedElapsed(sessionId)
		const state = this.sessions.get(sessionId)
		if (!state) return
		const current = state.messages.find((message) => message.id === id)
		if (!current || current.status !== status) return
		this.replace(sessionId, id, finishMessage(current, status, current.error, elapsedMs))
	}

	private async loadPersistedElapsed(sessionId: string): Promise<number | undefined> {
		try {
			const history = await this.fetchHistory(sessionId)
			for (let index = history.length - 1; index >= 0; index -= 1) {
				const entry = history[index]
				if (entry?.kind === 'turn_end') return entry.elapsedMs
			}
		} catch {
			// 历史读取失败不改变回合结果；没有可靠耗时时头部只显示“运行结束”。
		}
		return undefined
	}

	private replace(sessionId: string, id: string, next: ChatMessage): void {
		const state = this.sessions.get(sessionId)
		if (!state) return
		state.messages = state.messages.map((message) => (message.id === id ? next : message))
		this.syncVisible(sessionId)
	}
}
/** Shared for the lifetime of the console so route/page remounts cannot cancel background turns. */
export const harnessChatStore = new HarnessChatStore(() => new HarnessTransport())

// 认证身份被清除时由页面状态层自行复位，入口不需要认识具体页面 store。
onSessionCleared(() => harnessChatStore.reset())
