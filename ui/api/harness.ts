// Harness 传输层：浏览器侧对接本地 api_server 的桥。
//
// 前端不直接讲 ACP：kymido 把 ACP 的 session/update 帧翻成 NDJSON 事件。
// 本模块独占这条 HTTP 流与会话 id。

import { api, readAccessToken } from './client.js'

/** 工具展示类别，真实身份始终由 name 保留。
 * kind 只决定图标等前端表现，不参与工具调用。
 */
export type ChatToolKind = 'read' | 'search' | 'edit' | 'execute' | 'completion' | 'other'

/**
 * 按语义区分 assistant 正文、推理、最终报告与工具过程。
 * response_start/reset 只隔离模型尝试；done 由 send 返回终态，不传给 onEvent。
 */
export type ChatStreamEvent =
	| { type: 'text'; text: string; attempt_id: number }
	| { type: 'reasoning'; text: string; attempt_id: number }
	| { type: 'final'; text: string; attempt_id: number }
	| { type: 'response_start'; attempt_id: number }
	| { type: 'response_reset'; attempt_id: number }
	| {
			type: 'tool_start'
			id: string
			name: string
			kind: ChatToolKind
			title: string
			input?: string
	  }
	| { type: 'tool_end'; id: string; status: 'running' | 'completed' | 'failed'; output?: string }
	| { type: 'error'; message: string }

/** 回合生命周期，不是消息片段；done 与历史 turn_end 共用原因词。 */
export type ChatStopReason =
	| 'end_turn'
	| 'cancelled'
	| 'max_turn_requests'
	| 'final_missing'
	| 'failed'

export interface ChatTransport {
	send(
		input: string,
		signal: AbortSignal,
		onEvent: (event: ChatStreamEvent) => void,
	): Promise<ChatStopReason>
	setSession?(sessionId: string, cwd?: string | null): void
	cancel?(): void | Promise<void>
}

export interface HarnessStatus {
	enabled: boolean
	connected: boolean
	session_id?: string | null
}

/** 思考程度：与后端 harness_selection.thinking 一一对应。 */
export type ThinkingLevel = 'off' | 'low' | 'medium' | 'high' | 'xhigh' | 'max' | 'ultra'

/** 一个渠道下可被 Harness 使用的模型及其能力上限。 */
export interface HarnessModelView {
	model: string
	alias: string
	context_window: number
	output_max: number
	efforts: ThinkingLevel[]
	supports_text: boolean
	supports_vision: boolean
	configured: boolean
}

export interface HarnessChannelView {
	key: string
	name: string
	icon: string
	channel_type: string
	base_url: string
	models: HarnessModelView[]
	key_count: number
	headers: Record<string, string> | null
}

export interface HarnessSelection {
	channel_key: string
	model: string
	thinking: ThinkingLevel
}

export interface HarnessModels {
	channels: HarnessChannelView[]
	selected: HarnessSelection
}

export interface HarnessModelSaveRequest {
	channel_key: string
	model: string
	context_window: number
	output_max: number
	efforts: ThinkingLevel[]
	supports_text: boolean
	supports_vision: boolean
}

export interface HarnessModelSelectRequest {
	channel_key: string
	model: string
	thinking: ThinkingLevel
}

/** 渠道连接信息更新：headers 与 icon 由服务端合并进 settings。 */
export interface HarnessChannelSaveRequest {
	channel_key: string
	name?: string
	base_url?: string
	keys?: string[]
	channel_type?: string
	headers?: Record<string, string>
	icon?: string
}

export interface HarnessSession {
	session_id: string
	cwd: string
}

/** 会话在列表里的状态快照。`running` 只在该会话有在途 turn 时出现。 */
export type HarnessSessionStatus =
	| 'idle'
	| 'running'
	/** 阻塞态占位：未来与 ask 工具（等待审批/输入）结合时触发。 */
	| 'blocked'
	| 'completed'
	| 'cancelled'
	| 'failed'
	| 'max_iters'
	| 'final_missing'
	| 'archived'

export interface HarnessSessionSummary {
	session_id: string
	cwd: string
	/** git 仓库根（后端从 cwd 向上探测 .git）；不在仓库里时为 null。 */
	repo_root: string | null
	title: string | null
	archived: boolean
	pinned: boolean
	status: HarnessSessionStatus
	last_stop: string | null
	last_active_at: number | null
	workspace_id: string | null
}

export interface HarnessDirEntry {
	name: string
	path: string
	has_children: boolean
}

export interface HarnessDirListing {
	home: string
	path: string
	dirs: HarnessDirEntry[]
}

/** 持久化消息分类；turn_end 表示回合终态，toolKind 只用于展示。 */
export interface HarnessHistoryMessage {
	seq: number
	kind: 'input' | 'assistant' | 'final' | 'reasoning' | 'tool_call' | 'tool_result' | 'turn_end'
	text: string
	turnId?: number
	toolCallId?: string
	toolName?: string
	toolKind?: ChatToolKind
	toolTitle?: string
	toolInput?: string
	toolOutput?: string
	toolFailed?: boolean
	stopReason?: ChatStopReason
	error?: string
	elapsedMs?: number
}

// ---- 线上格式（harness ACP 原样透传 camelCase） ----

interface WireSession {
	sessionId: string
	cwd: string
	repoRoot: string | null
	title: string | null
	archived: boolean
	pinned: boolean
	status: string
	lastStop: string | null
	lastActiveAt: number | null
	workspaceId: string | null
}

interface WireDirEntry {
	name: string
	path: string
	hasChildren: boolean
}

interface WireDirListing {
	home: string
	path: string
	dirs: WireDirEntry[]
}

type WireHistoryMessage = HarnessHistoryMessage
interface WireError {
	code?: string
	message?: string
}

function headers(): HeadersInit {
	const token = readAccessToken()
	return {
		'content-type': 'application/json',
		...(token ? { authorization: `Bearer ${token}` } : {}),
	}
}

/** harness 的 fetch：401 时借 api 客户端的既有逻辑刷新凭据（失败则清除会话、外壳回到登录页），再重试一次。 */
async function harnessFetch(path: string, init: RequestInit = {}): Promise<Response> {
	let response = await fetch(path, { ...init, headers: headers() })
	if (response.status === 401) {
		const recovered = await api.get('/api/user/self').then(
			() => true,
			() => false,
		)
		if (recovered) response = await fetch(path, { ...init, headers: headers() })
	}
	return response
}

async function responseError(response: Response): Promise<Error> {
	try {
		const body = (await response.json()) as WireError
		return new Error(body.message ?? body.code ?? `HTTP ${response.status}`)
	} catch {
		return new Error(`HTTP ${response.status}`)
	}
}

async function getJson<T>(path: string): Promise<T> {
	const response = await harnessFetch(path)
	if (!response.ok) throw await responseError(response)
	return (await response.json()) as T
}

async function postJson<T>(path: string, body: unknown = {}): Promise<T> {
	const response = await harnessFetch(path, {
		method: 'POST',
		body: JSON.stringify(body),
	})
	if (!response.ok) throw await responseError(response)
	if (response.status === 204) return undefined as T
	return (await response.json()) as T
}

export async function harnessStatus(): Promise<HarnessStatus> {
	return await getJson<HarnessStatus>('/api/harness/status')
}

export async function harnessSessions(): Promise<HarnessSessionSummary[]> {
	const body = await getJson<{ sessions: WireSession[] }>('/api/harness/sessions')
	// 后端顺序是“置顶优先 + COALESCE(last_active_at, updated_at) 倒序 + id 倒序”。
	// 适配层只映射字段，不重排：时间视图和目录拆分都依赖这个顺序保证新/更新会话靠前。
	return (body.sessions ?? []).map((session) => ({
		session_id: session.sessionId,
		cwd: session.cwd,
		repo_root: session.repoRoot ?? null,
		title: session.title,
		archived: session.archived,
		pinned: session.pinned,
		status: session.status as HarnessSessionStatus,
		last_stop: session.lastStop,
		last_active_at: session.lastActiveAt,
		workspace_id: session.workspaceId,
	}))
}

export async function harnessCreateSession(
	input: { cwd?: string; title?: string } = {},
): Promise<HarnessSession> {
	return await postJson<HarnessSession>('/api/harness/session', input)
}

export async function harnessRenameSession(sessionId: string, title: string): Promise<void> {
	await postJson('/api/harness/session/rename', { session_id: sessionId, title })
}

export async function harnessArchiveSession(sessionId: string): Promise<void> {
	await postJson('/api/harness/session/archive', { session_id: sessionId })
}

export async function harnessUnarchiveSession(sessionId: string): Promise<void> {
	await postJson('/api/harness/session/unarchive', { session_id: sessionId })
}

export async function harnessPinSession(sessionId: string): Promise<void> {
	await postJson('/api/harness/session/pin', { session_id: sessionId })
}

export async function harnessUnpinSession(sessionId: string): Promise<void> {
	await postJson('/api/harness/session/unpin', { session_id: sessionId })
}

export async function harnessDeleteSession(sessionId: string): Promise<void> {
	await postJson('/api/harness/session/delete', { session_id: sessionId })
}

export async function harnessHistory(sessionId: string): Promise<HarnessHistoryMessage[]> {
	const body = await postJson<{ messages: WireHistoryMessage[] }>('/api/harness/session/history', {
		session_id: sessionId,
	})
	return body.messages ?? []
}

export async function harnessMarkRead(sessionId: string): Promise<void> {
	await postJson('/api/harness/session/read', { session_id: sessionId })
}

/** 取消指定会话的 turn；用于页面重载后恢复 running 状态时没有本地 transport 的情况。 */
export async function harnessCancelSession(sessionId: string): Promise<void> {
	const response = await fetch('/api/harness/cancel', {
		method: 'POST',
		headers: headers(),
		body: JSON.stringify({ session_id: sessionId }),
	})
	if (!response.ok) throw await responseError(response)
}

export async function harnessDirs(path?: string): Promise<HarnessDirListing> {
	const body = await postJson<WireDirListing>('/api/harness/dirs', path ? { path } : {})
	return {
		home: body.home,
		path: body.path,
		dirs: (body.dirs ?? []).map((entry) => ({
			name: entry.name,
			path: entry.path,
			has_children: entry.hasChildren,
		})),
	}
}

export async function harnessModels(): Promise<HarnessModels> {
	return await getJson<HarnessModels>('/api/harness/models')
}

export async function harnessSaveModel(input: HarnessModelSaveRequest): Promise<void> {
	await postJson<void>('/api/harness/models', input)
}

export async function harnessSelectModel(input: HarnessModelSelectRequest): Promise<void> {
	await postJson<void>('/api/harness/models/select', input)
}

export async function harnessSaveChannel(input: HarnessChannelSaveRequest): Promise<void> {
	await postJson<void>('/api/harness/models/channel', input)
}

export class HarnessTransport implements ChatTransport {
	private sessionId: string | null = null
	private cwd: string | null = null
	/** 本轮选择的渠道模型；页面状态层在发送前写入。 */
	selection: HarnessModelSelectRequest | null = null

	constructor(sessionId: string | null = null, cwd: string | null = null) {
		this.sessionId = sessionId
		this.cwd = cwd
	}

	setSession(sessionId: string, cwd?: string | null): void {
		this.sessionId = sessionId
		this.cwd = cwd ?? null
	}

	async ensureSession(cwd?: string | null): Promise<string> {
		if (this.sessionId) return this.sessionId
		const session = await harnessCreateSession({ cwd: cwd ?? this.cwd ?? undefined })
		this.sessionId = session.session_id
		this.cwd = session.cwd
		return this.sessionId
	}

	async send(
		input: string,
		signal: AbortSignal,
		onEvent: (event: ChatStreamEvent) => void,
	): Promise<ChatStopReason> {
		const sessionId = await this.ensureSession()
		const response = await harnessFetch('/api/harness/prompt', {
			method: 'POST',

			body: JSON.stringify({
				session_id: sessionId,
				text: input,
				cwd: this.cwd ?? undefined,
				...(this.selection ?? {}),
			}),
			signal,
		})
		if (!response.ok) throw await responseError(response)

		const reader = response.body?.getReader()
		if (!reader) throw new Error('harness stream unavailable')

		const decoder = new TextDecoder()
		let buffer = ''
		let stopReason: ChatStopReason = 'failed'
		let receivedDone = false

		const handleLine = (line: string): void => {
			if (!line.trim() || receivedDone) return
			const event = JSON.parse(line) as
				| ChatStreamEvent
				| { type: 'done'; stop_reason: ChatStopReason }
			if (event.type === 'done') {
				stopReason = event.stop_reason
				receivedDone = true
				return
			}
			onEvent(event)
		}

		try {
			while (true) {
				const { value, done } = await reader.read()
				if (done) break
				buffer += decoder.decode(value, { stream: true })
				let newline = buffer.indexOf('\n')
				while (newline >= 0) {
					handleLine(buffer.slice(0, newline))
					buffer = buffer.slice(newline + 1)
					newline = buffer.indexOf('\n')
				}
			}
			if (buffer) handleLine(buffer)
			return stopReason
		} catch (error) {
			if (receivedDone) return stopReason
			if (signal.aborted) return 'cancelled'
			throw error
		} finally {
			reader.releaseLock()
		}
	}

	async cancel(): Promise<void> {
		if (!this.sessionId) return
		await fetch('/api/harness/cancel', {
			method: 'POST',
			headers: headers(),
			body: JSON.stringify({ session_id: this.sessionId }),
		}).catch(() => {})
	}
}
