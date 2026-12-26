// 会话树的共享状态：列表、当前选中。
//
// 侧边栏与聊天页共用同一个模块实例，因此切换会话不需要额外的
// 上下文。所有写操作成功后都会刷新列表，状态始终以 harness 为准。
import {
	harnessArchiveSession,
	harnessCreateSession,
	harnessDeleteSession,
	harnessDirs,
	harnessForkSession,
	harnessMarkRead,
	harnessPinSession,
	harnessRenameSession,
	harnessSessions,
	harnessUnarchiveSession,
	harnessUnpinSession,
	onSessionCleared,
	type HarnessSessionSummary,
} from '$api'
import { harnessChatStore } from './hooks.svelte.js'
import { harnessModelState } from './model_state.svelte.js'
import { transcriptTransition } from './transcript_transition.svelte.js'

class HarnessSessionState {
	// ── 响应式状态 ───────────────────────────────────────

	sessions = $state<HarnessSessionSummary[]>([])
	selectedId = $state<string | null>(null)
	creating = $state(false)
	draftCwd = $state<string | null>(null)
	homePath = $state('')
	error = $state<string | null>(null)
	/// 仅保留“本页刚发起、尚未被后端快照确认”的乐观 running。
	private readonly pendingRunning = new Set<string>()
	private refreshSeq = 0

	// ── 派生选择器 ───────────────────────────────────────

	selected = $derived(
		this.creating
			? null
			: (this.sessions.find((session) => session.session_id === this.selectedId) ?? null),
	)
	activeSessions = $derived(this.sessions.filter((session) => !session.archived))
	archivedSessions = $derived(this.sessions.filter((session) => session.archived))
	// ── 列表刷新与选择 ───────────────────────────────────

	async refresh(): Promise<void> {
		const seq = ++this.refreshSeq
		this.error = null
		try {
			const sessions = await harnessSessions()
			if (seq !== this.refreshSeq) return
			this.sessions = sessions.map((session) =>
				!session.archived && this.pendingRunning.has(session.session_id)
					? { ...session, status: 'running' }
					: session,
			)
			// 选中的会话被删除或归档时，回退到活跃列表第一条。
			const selectedSession = sessions.find((s) => s.session_id === this.selectedId)
			if (this.selectedId !== null && (!selectedSession || selectedSession.archived)) {
				this.selectedId = sessions.find((s) => !s.archived)?.session_id ?? null
			}
			if (this.selectedId === null) {
				this.selectedId = sessions.find((s) => !s.archived)?.session_id ?? null
			}
		} catch {
			// 刷新失败保留既有列表，避免列表闪断；写操作错误由 error 状态在侧边栏展示。
		}
	}

	select(sessionId: string | null): void {
		// 归档会话不进入聊天视图，只有活跃会话可以被选中。
		if (sessionId && this.sessions.find((s) => s.session_id === sessionId)?.archived) return
		this.creating = false
		this.draftCwd = null
		const prevId = this.selectedId
		this.selectedId = sessionId
		if (sessionId) {
			void this.acknowledge(sessionId)
		}
		if (prevId && prevId !== sessionId) {
			void this.acknowledge(prevId)
		}
	}

	async acknowledge(sessionId: string): Promise<void> {
		const target = this.sessions.find((s) => s.session_id === sessionId)
		if (
			target &&
			(target.status === 'running' || target.status === 'archived' || target.status === 'idle')
		) {
			return
		}
		try {
			await harnessMarkRead(sessionId)
			await this.refresh()
		} catch {
			// 已读确认失败时保留后端快照；下一次刷新会重试。
		}
	}

	markRunning(sessionId: string, running: boolean): void {
		if (running) {
			this.pendingRunning.add(sessionId)
		} else {
			this.pendingRunning.delete(sessionId)
		}
		this.sessions = this.sessions.map((s) =>
			s.session_id === sessionId
				? { ...s, status: running ? 'running' : s.status === 'running' ? 'idle' : s.status }
				: s,
		)
	}

	markStopped(sessionId: string): void {
		// 终态以后端快照为准；这里只撤销乐观 running，随后由 refresh 拉取真实状态。
		this.pendingRunning.delete(sessionId)
	}

	startCreate(): void {
		this.creating = true
		if (!this.draftCwd) {
			this.draftCwd = this.selected?.cwd ?? this.homePath ?? null
		}
	}
	setDraftCwd(cwd: string): void {
		this.draftCwd = cwd
	}

	/** 首次进入页面时解析 $HOME，供新建会话和目录选择器作为默认起点。 */
	async ensureHomeLoaded(): Promise<void> {
		if (this.homePath) return
		try {
			const listing = await harnessDirs()
			this.homePath = listing.home
			if (this.creating && !this.draftCwd) this.draftCwd = listing.home
		} catch {
			// 目录服务不可用不阻塞聊天；用户仍可手动输入已有工作目录。
		}
	}

	/** 认证身份变化时清空所有会话选择与本地影子状态，避免跨账号残留。 */
	reset(): void {
		this.refreshSeq += 1
		this.sessions = []
		this.selectedId = null
		this.creating = false
		this.draftCwd = null
		this.homePath = ''
		this.error = null
		this.pendingRunning.clear()
		// 跨账号残留：草稿态选择一并回到全局默认。
		harnessModelState.unbindSession()
	}

	/** 没有选中会话或处于新建草稿态时创建一个会话，并返回它。 */
	async ensureSession(cwd?: string): Promise<HarnessSessionSummary> {
		if (!this.creating && this.selected) return this.selected
		const chosenCwd = cwd ?? this.draftCwd ?? this.homePath ?? undefined
		const created = await harnessCreateSession(chosenCwd ? { cwd: chosenCwd } : {})
		await this.refresh()
		const found = this.sessions.find((session) => session.session_id === created.session_id)
		if (!found) throw new Error('created session is missing from the list')
		this.creating = false
		this.draftCwd = null
		this.selectedId = found.session_id
		return found
	}

	// ── 会话写操作 ───────────────────────────────────────

	async rename(sessionId: string, title: string): Promise<void> {
		await this.run(() => harnessRenameSession(sessionId, title))
	}

	async archive(sessionId: string): Promise<void> {
		await this.run(() => harnessArchiveSession(sessionId))
	}

	async unarchive(sessionId: string): Promise<void> {
		await this.run(() => harnessUnarchiveSession(sessionId))
	}

	async pin(sessionId: string): Promise<void> {
		await this.run(() => harnessPinSession(sessionId))
	}

	async unpin(sessionId: string): Promise<void> {
		await this.run(() => harnessUnpinSession(sessionId))
	}

	/** 在 head 处分叉会话，并切换到新会话。 */
	async fork(sessionId: string): Promise<void> {
		this.error = null
		if (transcriptTransition.hidden) return
		const source = this.sessions.find((session) => session.session_id === sessionId)
		const fade = transcriptTransition.hide({ loading: true })
		try {
			const forked = await harnessForkSession(sessionId)
			// 先插入本地乐观行并立即切换，列表刷新在后台补齐真实快照。
			if (source && !this.sessions.some((session) => session.session_id === forked)) {
				const optimistic: HarnessSessionSummary = {
					...source,
					session_id: forked,
					title: source.title != null ? `${source.title} (fork)` : null,
					archived: false,
					pinned: false,
					status: 'idle',
					last_stop: null,
					last_active_at: Date.now(),
				}
				this.sessions = [optimistic, ...this.sessions]
			}
			this.creating = false
			this.selectedId = forked
			// 新会话继承源会话自己的模型选择（必须在 load 快照默认选择之前写入）。
			harnessModelState.forkSelection(sessionId, forked)
			void this.refresh()
			// 等淡出结束并加载完新会话历史后再淡入，重渲染全程不可见。
			await fade
			await harnessChatStore.load(forked)
		} catch (error) {
			this.error = error instanceof Error ? error.message : String(error)
		} finally {
			await transcriptTransition.reveal()
		}
	}

	async remove(sessionId: string): Promise<void> {
		await this.run(async () => {
			await harnessDeleteSession(sessionId)
			// 会话没了，它自己那份选择也一并丢掉，避免下次同 id 命中残留。
			harnessModelState.dropSelection(sessionId)
			if (this.selectedId === sessionId) this.selectedId = null
		})
	}

	private async run(action: () => Promise<void>): Promise<void> {
		this.error = null
		try {
			await action()
			await this.refresh()
		} catch (error) {
			this.error = error instanceof Error ? error.message : String(error)
		}
	}
}

export const harnessSessionState = new HarnessSessionState()

// 认证身份被清除时由页面状态层自行复位，入口不需要认识具体页面 store。
onSessionCleared(() => harnessSessionState.reset())
