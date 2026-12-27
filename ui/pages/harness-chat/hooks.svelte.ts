// 页面状态层：按会话隔离的消息列表、后台流式传输生命周期与取消。
//
// 切换会话不会取消正在后台运行的 turn：每个会话独立持有自己的消息列表、
// running/error 状态与 AbortController。切走后再切回同一会话时，会直接
// 恢复其当前内存态（含仍在流式输出的思考/工具/正文），无需重新拉取或打断它。
import type { ChatMessageState as ChatMessage, ChatStatus } from '$kit/chat-message/index.js'
import { chainPhaseOf, type ChainPhase } from '$kit/chat-message/chain_phase.js'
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
	error: string | null
	abort: AbortController | null
	loadSeq: number
	loading: boolean
	loaded: boolean
	/// 进行中的历史加载；并发的 load 等待同一次请求，不提前返回。
	pendingLoad: Promise<void> | null
	/// 已加载过的分支快照：key 是 checkout 目标 seq 或分支最后一条用户消息 seq。
	branches: Map<number, ChatMessage[]>
}

function emptyRunState(): SessionRunState {
	return {
		messages: [],
		running: false,
		error: null,
		loading: false,
		abort: null,
		loadSeq: 0,
		loaded: false,
		pendingLoad: null,
		branches: new Map(),
	}
}

function lastUserSeq(messages: ChatMessage[]): number | null {
	for (let index = messages.length - 1; index >= 0; index -= 1) {
		const message = messages[index]
		if (message?.role === 'user') return message.seq ?? null
	}
	return null
}

function sameVersion(a: ChatMessage['version'], b: ChatMessage['version']): boolean {
	if (a === b) return true
	if (!a || !b) return false
	return (
		a.index === b.index &&
		a.count === b.count &&
		(a.prevSeq ?? null) === (b.prevSeq ?? null) &&
		(a.nextSeq ?? null) === (b.nextSeq ?? null)
	)
}

export class HarnessChatStore {
	messages = $state<ChatMessage[]>([])
	running = $state(false)
	loading = $state(false)
	error = $state<string | null>(null)
	/** 正在流式的会话 → 当前链阶段：会话树的点阵与聊天室头行读同一份。 */
	phases = $state<Record<string, ChainPhase>>({})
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
			// 每个会话用它自己的选择：首次发送时把当时的默认选择快照给它。
			harnessModelState.bindSession(sessionId)
			const active = harnessModelState.active
			const current = harnessModelState.current
			transport.selection = active.model
				? current && current.model.model === active.model
					? {
						model: current.model.model,
						thinking: effectiveThinking(
							sortEfforts(current.model.efforts),
							active.thinking,
						),
						context_window: current.model.context_window,
					}
					: { model: active.model, thinking: active.thinking, context_window: 0 }
				: null
		}
		return transport
	}

	private syncVisible(sessionId: string): void {
		this.recordPhase(sessionId)
		if (this.activeSessionId !== sessionId) return
		const state = this.getOrCreateState(sessionId)
		this.messages = state.messages
		this.running = state.running
		this.error = state.error
		this.loading = state.loading
	}

	/** 记录该会话正在流式消息的链阶段（thinking/writing/coding/syncing）；不在流式就删掉。 */
	private recordPhase(sessionId: string): void {
		const state = this.sessions.get(sessionId)
		const last = state?.messages.at(-1)
		const streaming =
			Boolean(state?.running) && last?.role === 'assistant' && last.status === 'streaming'
		const phase = streaming && last ? chainPhaseOf(last) : null
		const previous = this.phases[sessionId] ?? null
		if (previous === phase) return
		const next = { ...this.phases }
		if (phase === null) delete next[sessionId]
		else next[sessionId] = phase
		this.phases = next
	}

	/** 把当前消息快照登记到分支缓存；只按目标分支 seq 与最后一条用户消息 seq 建索引。 */
	private cacheBranch(state: SessionRunState, branchSeq?: number): void {
		const snapshot = state.messages
		if (branchSeq != null) state.branches.set(branchSeq, snapshot)
		const lastSeq = lastUserSeq(snapshot)
		if (lastSeq != null) state.branches.set(lastSeq, snapshot)
	}

	/** 已缓存的分支快照；没有缓存时返回 null。 */
	branchSnapshot(sessionId: string, seq: number): ChatMessage[] | null {
		return this.sessions.get(sessionId)?.branches.get(seq) ?? null
	}

	/** 切换到新建草稿态：不取消任何后台运行中的会话，只把当前视图清空。 */
	clearView(): void {
		this.activeSessionId = null
		this.messages = []
		this.running = false
		this.error = null
		this.loading = false
		// 草稿态回到全局默认选择，不改写任何会话自己的那份。
		harnessModelState.unbindSession()
	}

	/** 切换到目标会话。若该会话正在后台运行或已缓存，直接展示其状态；否则从后端加载历史。 */
	async load(sessionId: string): Promise<void> {
		this.activeSessionId = sessionId
		// 菜单与发送跟随该会话自己的模型选择（首次进入时快照当时的默认选择）。
		harnessModelState.bindSession(sessionId)
		const state = this.getOrCreateState(sessionId)
		this.syncVisible(sessionId)

		if (state.running || state.loaded) return
		if (state.loading) {
			// 并发 load 等待同一次历史请求；调用方需要历史就绪时不会提前返回。
			await state.pendingLoad
			return
		}

		const task = this.performLoad(sessionId, state)
		state.pendingLoad = task
		try {
			await task
		} finally {
			if (state.pendingLoad === task) state.pendingLoad = null
		}
	}

	private async performLoad(sessionId: string, state: SessionRunState): Promise<void> {
		const seq = ++state.loadSeq
		state.loading = true
		this.syncVisible(sessionId)
		try {
			const history = await this.fetchHistory(sessionId)
			if (seq !== state.loadSeq) return
			if (!state.running) {
				state.messages = messagesFromHistory(history)
				state.loaded = true
				this.cacheBranch(state)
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

	/** 本地丢弃指定用户消息及其之后的消息；用于编辑后重新发送，避免整段历史重载。 */
	truncateFrom(sessionId: string, messageId: string): boolean {
		const state = this.sessions.get(sessionId)
		if (!state) return false
		const index = state.messages.findIndex((message) => message.id === messageId)
		if (index < 0) return false
		// 旧路径将被改写，已缓存的分支快照与在途的元数据同步都不再可信。
		state.branches.clear()
		state.loadSeq += 1
		state.messages = state.messages.slice(0, index)
		this.syncVisible(sessionId)
		return true
	}

	/** 展示指定 seq 所属分支：命中缓存时直接替换消息，否则静默重拉历史并登记缓存。 */
	async showBranch(sessionId: string, seq: number): Promise<void> {
		const state = this.getOrCreateState(sessionId)
		const cached = state.branches.get(seq)
		if (cached) {
			if (state.running) return
			// 让进行中的旧历史请求失效，避免迟到响应覆盖缓存快照。
			state.loadSeq += 1
			state.messages = cached
			state.loaded = true
			state.loading = false
			this.syncVisible(sessionId)
			return
		}
		await this.refresh(sessionId, seq)
	}

	/** 静默重拉历史并重建消息，用于分支切换；不切换 loading 骨架。 */
	async refresh(sessionId: string, branchSeq?: number): Promise<void> {
		const state = this.getOrCreateState(sessionId)
		const seq = ++state.loadSeq
		try {
			const history = await this.fetchHistory(sessionId)
			if (seq !== state.loadSeq) return
			if (!state.running) {
				state.messages = messagesFromHistory(history)
				state.loaded = true
				this.cacheBranch(state, branchSeq)
			}
			// 刷新接管了更早的历史加载；无论是否有新消息都必须结束骨架态。
			state.loading = false
			this.syncVisible(sessionId)
		} catch (error) {
			if (seq !== state.loadSeq) return
			state.loading = false
			state.error = error instanceof Error ? error.message : String(error)
			this.syncVisible(sessionId)
		}
	}

	/** 从历史补齐已有用户消息的 seq/parentSeq/version，不重建助手消息。 */
	async syncMetadata(sessionId: string): Promise<void> {
		const state = this.getOrCreateState(sessionId)
		const seq = state.loadSeq
		try {
			const history = await this.fetchHistory(sessionId)
			// 期间发生过分支切换、刷新或发送时，这份历史已不是当前视图对应的分支。
			if (seq !== state.loadSeq || state.running) return
			const inputs = history.filter((entry) => entry.kind === 'input')
			let index = 0
			let userCount = 0
			state.messages = state.messages.map((message) => {
				if (message.role !== 'user') return message
				userCount += 1
				const entry = inputs[index]
				index += 1
				if (!entry) return message
				const entrySeq = entry.seq
				const parentSeq = entry.parentSeq ?? null
				const version = entry.version ?? undefined
				if (
					message.seq === entrySeq &&
					(message.parentSeq ?? null) === parentSeq &&
					sameVersion(message.version, version)
				) {
					return message
				}
				return { ...message, seq: entrySeq, parentSeq, version }
			})
			const lastSeq = lastUserSeq(state.messages)
			if (lastSeq != null && lastSeq === inputs.at(-1)?.seq && userCount === inputs.length) {
				// 本地消息与历史一一对应时才把当前快照登记为分支缓存。
				this.cacheBranch(state)
			}
			this.syncVisible(sessionId)
		} catch {
			// 元数据补齐失败不影响对话本身。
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
		// 新回合会成为新的叶子，旧的叶子索引不再指向原分支快照。
		state.branches.clear()
		state.messages = [...state.messages, createUserMessage(input), assistant]
		state.error = null
		state.running = true
		state.loaded = true
		// 发送使进行中的历史加载失效；必须同时结束 loading，否则骨架会永久停留。
		state.loading = false
		++state.loadSeq
		this.syncVisible(sessionId)
		const generation = this.generation

		const controller = new AbortController()
		state.abort = controller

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
				// 后端已经推了 error 事件时优先显示它的具体原因，否则用通用文案。
				this.fail(sessionId, assistant.id, reply?.error || t('chat.turn_failed'), elapsedMs)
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
		this.loading = false
		this.error = null
		this.phases = {}
		harnessModelState.unbindSession()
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
