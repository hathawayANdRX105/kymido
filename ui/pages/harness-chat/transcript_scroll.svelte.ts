// 会话滚动的跟随状态机：运行中贴住直播底部；用户接管后停止，空闲 10s 再恢复跟随。
// 跟随状态按会话保存/恢复：切到别的会话再回来，不会把上一条会话的位置当成当前会话。
// 回合结束且该会话没有被聚焦时，把这一轮的用户消息恢复到视口顶部，而不是停在模型回复中间。
// 组件只把 DOM 节点传进来，观察器、动画与跟随状态都由本类持有。
import { cubicOut } from 'svelte/easing'
import { tick } from 'svelte'

const bottomThreshold = 96
/** 用户最后一次滚动/触摸/按键之后，静置多久恢复自动跟随。 */
const idleFollowMs = 10_000

export interface TranscriptScrollInput {
	/** 主面板滚动容器。 */
	viewport: () => HTMLElement | null
}

/** 每条会话自己的跟随状态；切换会话时保存与恢复。 */
interface SessionScrollState {
	pinned: boolean
	userTookOver: boolean
	collapseWork: boolean
	scrollTop: number
	wasStreaming: boolean
}

export class TranscriptScroll {
	/** 回合结束时强制折叠工作过程；只在用户不在看会话时置 true。 */
	collapseWork = $state(false)

	private readonly input: TranscriptScrollInput
	private content: HTMLElement | null = null
	private sessions = new Map<string, SessionScrollState>()
	private followKey = ''
	private pinned = true
	private previousComposerHeight = 0
	private wasLive = false
	private userTookOver = false
	private anchored = false
	/** 页面可见且窗口有焦点，才认为用户正在看这个会话。 */
	private watching = isWatching()
	private lastIntentAt = 0
	private idleTimer: (() => void) | null = null
	private frame: number | null = null
	private chaseFrame: number | null = null
	private restoring = false
	private restoreTimer: (() => void) | null = null
	private restoreTop: number | null = null
	private captured: string | null = null

	constructor(input: TranscriptScrollInput) {
		this.input = input
	}

	/** 挂上监听与观察器；返回的清理函数在组件卸载时调用。 */
	attach(content: HTMLElement, viewport: HTMLElement): () => void {
		this.content = content
		viewport.addEventListener('scroll', this.onscroll, { passive: true })
		viewport.addEventListener('wheel', this.onUserIntent, { passive: true })
		viewport.addEventListener('touchmove', this.onUserIntent, { passive: true })
		viewport.addEventListener('pointerdown', this.onPointerDown)
		viewport.addEventListener('click', this.onCollapsibleClick)
		viewport.addEventListener('keydown', this.onKeydown)
		document.addEventListener('visibilitychange', this.syncWatching)
		window.addEventListener('focus', this.syncWatching)
		window.addEventListener('blur', this.syncWatching)
		const resizeObserver = new ResizeObserver(() => this.followContent())
		const mutationObserver = new MutationObserver(() => this.followContent())
		resizeObserver.observe(content)
		resizeObserver.observe(viewport)
		mutationObserver.observe(content, { subtree: true, childList: true, characterData: true })
		return () => {
			viewport.removeEventListener('scroll', this.onscroll)
			viewport.removeEventListener('wheel', this.onUserIntent)
			viewport.removeEventListener('touchmove', this.onUserIntent)
			viewport.removeEventListener('pointerdown', this.onPointerDown)
			viewport.removeEventListener('click', this.onCollapsibleClick)
			viewport.removeEventListener('keydown', this.onKeydown)
			document.removeEventListener('visibilitychange', this.syncWatching)
			window.removeEventListener('focus', this.syncWatching)
			window.removeEventListener('blur', this.syncWatching)
			resizeObserver.disconnect()
			mutationObserver.disconnect()
			this.content = null
			this.clearIdle()
			this.cancelScroll()
			this.endRestore()
		}
	}

	/** DOM 更新前保存当前会话的位置：切换时旧内容还没被替换。 */
	capture(nextKey: string): void {
		if (nextKey === this.followKey || !this.followKey) return
		const viewport = this.input.viewport()
		this.sessions.set(this.followKey, {
			pinned: this.pinned,
			userTookOver: this.userTookOver,
			collapseWork: this.collapseWork,
			scrollTop: viewport?.scrollTop ?? 0,
			wasStreaming: this.wasLive,
		})
		this.captured = this.followKey
	}
	/**
	 * 切到另一条会话：先保存当前会话的状态，再按目标会话自己的状态恢复。
	 * 返回是否发生了切换；切换这一拍不要再把 live 当成一次回合开始/结束。
	 */
	syncFollow(followKey: string, live: boolean): boolean {
		if (followKey === this.followKey) return false
		const viewport = this.input.viewport()
		if (this.followKey && this.captured !== this.followKey) {
			this.sessions.set(this.followKey, {
				pinned: this.pinned,
				userTookOver: this.userTookOver,
				collapseWork: this.collapseWork,
				scrollTop: viewport?.scrollTop ?? 0,
				wasStreaming: this.wasLive,
			})
		}
		this.captured = null
		this.followKey = followKey
		this.beginRestore()
		this.restoreTop = null
		this.clearIdle()
		this.cancelScroll()
		const saved = this.sessions.get(followKey)
		this.wasLive = live
		if (live) {
			this.pinned = true
			this.userTookOver = false
			this.anchored = false
			this.collapseWork = false
			void tick().then(() => this.scrollToBottom(true))
			return true
		}
		if (saved && !saved.wasStreaming) {
			const { pinned, userTookOver, collapseWork, scrollTop } = saved
			this.pinned = pinned
			this.userTookOver = userTookOver
			this.collapseWork = collapseWork
			this.anchored = false
			this.restoreTop = scrollTop
			void tick().then(() => this.applyRestore())
			return true
		}
		// 首次进入，或离开时还在运行、现在已完成：把这一轮的用户消息放到顶部。
		this.pinned = false
		this.userTookOver = false
		this.collapseWork = saved?.wasStreaming ?? false
		this.anchored = true
		void tick().then(() => this.applyAnchor())
		return true
	}

	/** 输入框高度变化会改变消息区底边，贴底时重新对齐。 */
	syncComposerHeight(height: number): void {
		if (height === this.previousComposerHeight) return
		this.previousComposerHeight = height
		if (this.pinned) void tick().then(() => this.scrollToBottom(true))
	}

	/** 助手是否正在流式输出；回合开始/结束各触发一次。 */
	onLiveChange(live: boolean): void {
		if (live) {
			this.wasLive = true
			this.collapseWork = false
			// 发送后先把用户消息钉在顶部，不跟随；静置 10s 再交给自动跟随。
			this.pinned = false
			this.userTookOver = false
			this.anchored = true
			this.applyAnchor()
			this.lastIntentAt = Date.now()
			this.scheduleIdle()
			return
		}
		if (!this.wasLive) return
		this.wasLive = false
		this.clearIdle()
		this.anchored = false
		if (this.watching) {
			if (!this.userTookOver) void tick().then(() => this.scrollToBottom(true))
			return
		}
		// 该会话没有被看：收起工作过程，并把这一轮的用户消息恢复到顶部。
		this.collapseWork = true
		this.pinned = false
		this.anchored = false
		void tick().then(() => this.anchorUserMessage(true))
	}

	private followContent = (): void => {
		if (this.restoreTop !== null) {
			this.applyRestore()
			return
		}
		if (this.anchored) {
			this.applyAnchor()
			return
		}
		if (!this.pinned) return
		this.startChase()
	}

	/** 会话切回时目标位置可能比当前骨架高：等真实内容长到足够高再落位。 */
	private applyRestore(): void {
		if (this.restoreTop === null) return
		const viewport = this.input.viewport()
		if (!viewport) return
		const max = Math.max(0, viewport.scrollHeight - viewport.clientHeight)
		viewport.scrollTop = Math.min(this.restoreTop, max)
		if (max >= this.restoreTop) this.restoreTop = null
	}

	/** 连续跟随用指数缓动追逐底部，避免每个流式分片都硬跳。 */
	private startChase(): void {
		const viewport = this.input.viewport()
		if (!viewport) return
		if (typeof requestAnimationFrame === 'undefined') {
			viewport.scrollTop = Math.max(0, viewport.scrollHeight - viewport.clientHeight)
			return
		}
		if (this.chaseFrame !== null) return
		const step = (): void => {
			const target = this.input.viewport()
			if (!target || !this.pinned) {
				this.chaseFrame = null
				return
			}
			const bottom = Math.max(0, target.scrollHeight - target.clientHeight)
			const delta = bottom - target.scrollTop
			if (Math.abs(delta) < 0.5) {
				target.scrollTop = bottom
				this.chaseFrame = null
				return
			}
			target.scrollTop += delta * 0.3
			this.chaseFrame = requestAnimationFrame(step)
		}
		this.chaseFrame = requestAnimationFrame(step)
	}

	private scrollToBottom(smooth: boolean): void {
		const viewport = this.input.viewport()
		if (!viewport) return
		const target = Math.max(0, viewport.scrollHeight - viewport.clientHeight)
		if (smooth) {
			this.animateTo(target)
			return
		}
		this.cancelScroll()
		viewport.scrollTop = target
	}

	private anchorUserMessage(smooth: boolean): void {
		const viewport = this.input.viewport()
		const user = this.lastUserMessage()
		if (!viewport || !user) return
		const offset = this.layoutOffset(user, viewport)
		const target = Math.max(0, viewport.scrollTop + offset - 8)
		if (smooth) {
			this.animateTo(target)
			return
		}
		this.cancelScroll()
		viewport.scrollTop = target
	}

	/** 内容还不够高时先停在底部，继续增长直到用户消息能贴到顶部。 */
	private applyAnchor(): void {
		const viewport = this.input.viewport()
		const user = this.lastUserMessage()
		if (!viewport || !user) return
		const offset = this.layoutOffset(user, viewport)
		const max = Math.max(0, viewport.scrollHeight - viewport.clientHeight)
		const target = viewport.scrollTop + offset - 8
		if (target >= max) {
			viewport.scrollTop = max
			return
		}
		viewport.scrollTop = Math.max(0, target)
		this.anchored = false
	}

	/** 布局偏移；offsetTop 链忽略入场动画的 transform，量不到时退回 rect。 */
	private layoutOffset(element: Element, viewport: HTMLElement): number {
		if (
			typeof HTMLElement === 'undefined' ||
			!(element instanceof HTMLElement) ||
			!(viewport instanceof HTMLElement)
		) {
			return element.getBoundingClientRect().top - viewport.getBoundingClientRect().top
		}
		return pageTop(element) - pageTop(viewport)
	}

	private lastUserMessage(): Element | null {
		const content = this.content
		if (!content || typeof content.querySelectorAll !== 'function') return null
		const nodes = [...content.querySelectorAll('[data-chat-role]')]
		let assistant = -1
		for (let i = nodes.length - 1; i >= 0; i--) {
			if (nodes[i].getAttribute('data-chat-role') === 'assistant') {
				assistant = i
				break
			}
		}
		for (let i = assistant >= 0 ? assistant - 1 : nodes.length - 1; i >= 0; i--) {
			if (nodes[i].getAttribute('data-chat-role') === 'user') return nodes[i]
		}
		return null
	}

	/** cubicOut 缓动；连续跟随直接贴住增长，离散跳转才走动画。 */
	private animateTo(target: number): void {
		const viewport = this.input.viewport()
		if (!viewport) return
		const max = Math.max(0, viewport.scrollHeight - viewport.clientHeight)
		const end = Math.max(0, Math.min(target, max))
		const start = viewport.scrollTop
		const delta = end - start
		if (Math.abs(delta) < 1) return
		if (typeof requestAnimationFrame === 'undefined') {
			viewport.scrollTop = end
			return
		}
		const duration = Math.min(320, Math.max(120, Math.abs(delta) * 0.5))
		const started = performance.now()
		this.cancelScroll()
		const step = (now: number): void => {
			const progress = Math.min(1, (now - started) / duration)
			viewport.scrollTop = start + delta * cubicOut(progress)
			this.frame = progress < 1 ? requestAnimationFrame(step) : null
		}
		this.frame = requestAnimationFrame(step)
	}

	private cancelScroll(): void {
		if (this.frame !== null) {
			cancelAnimationFrame(this.frame)
			this.frame = null
		}
		if (this.chaseFrame !== null) {
			cancelAnimationFrame(this.chaseFrame)
			this.chaseFrame = null
		}
	}

	private scheduleIdle(): void {
		this.clearIdle()
		const wait = Math.max(0, idleFollowMs - (Date.now() - this.lastIntentAt))
		const handle = setTimeout(() => {
			this.idleTimer = null
			if (Date.now() - this.lastIntentAt < idleFollowMs) return
			// 静置足够久：恢复跟随并平滑贴到底部。
			this.pinned = true
			this.userTookOver = false
			this.anchored = false
			this.scrollToBottom(true)
		}, wait)
		this.idleTimer = () => clearTimeout(handle)
	}

	private clearIdle(): void {
		if (!this.idleTimer) return
		this.idleTimer()
		this.idleTimer = null
	}

	/** 会话切换后的短窗口：忽略旧会话遗留的 scroll 事件，避免把 pinned 又拉回底部。 */
	private beginRestore(): void {
		this.endRestore()
		this.restoring = true
		const handle = setTimeout(() => {
			this.restoring = false
			this.restoreTimer = null
		}, 120)
		this.restoreTimer = () => clearTimeout(handle)
	}

	private endRestore(): void {
		this.restoreTimer?.()
		this.restoreTimer = null
		this.restoring = false
	}

	private syncWatching = (): void => {
		const was = this.watching
		this.watching = isWatching()
		if (!was && this.watching && this.pinned) void tick().then(() => this.scrollToBottom(true))
	}

	/** 用户接管：停止跟随，后续增长不再追底。 */
	private stopFollowing = (): void => {
		this.pinned = false
		this.userTookOver = true
		this.anchored = false
		this.restoreTop = null
		this.endRestore()
		this.cancelScroll()
	}

	/** 任何主动滚动/触摸/按键都视为用户接管：停止跟随，重新开始 10s 静置计时。 */
	private onUserIntent = (): void => {
		this.stopFollowing()
		this.lastIntentAt = Date.now()
		this.scheduleIdle()
	}

	private onPointerDown = (event: PointerEvent): void => {
		// 只有点中滚动容器本身（滚动条或空白）才算接管；点消息内容不算。
		if (event.target === this.input.viewport()) this.onUserIntent()
	}

	/**
	 * 点中内容里的折叠触发器（思考链标题、步骤行）：停止追底跟随，点击位置保持不动，
	 * 展开的内容在原处向下延伸。与用户接管同一套状态，只是不恢复 10s 静置跟随。
	 */
	private onCollapsibleClick = (event: MouseEvent): void => {
		const target = event.target as { closest?: (selector: string) => unknown } | null
		if (!target || typeof target.closest !== 'function') return
		if (!target.closest('[data-slot="collapsible-trigger"]')) return
		this.stopFollowing()
		this.clearIdle()
	}

	private onKeydown = (event: KeyboardEvent): void => {
		if (['ArrowUp', 'PageUp', 'Home'].includes(event.key)) this.onUserIntent()
	}

	private onscroll = (): void => {
		if (this.restoring) return
		const viewport = this.input.viewport()
		if (!viewport) return
		const maxScroll = viewport.scrollHeight - viewport.clientHeight
		const distance = maxScroll - viewport.scrollTop
		// 只负责“回到贴底就恢复跟随”；向上离开由用户意图事件判定，避免和程序化滚动打架。
		if (distance < bottomThreshold) {
			this.pinned = true
			this.userTookOver = false
		}
	}
}

function pageTop(element: HTMLElement): number {
	let top = 0
	let node: HTMLElement | null = element
	while (node) {
		top += node.offsetTop
		node = node.offsetParent as HTMLElement | null
	}
	return top
}

function isWatching(): boolean {
	if (typeof document === 'undefined') return true
	return document.visibilityState === 'visible' && document.hasFocus()
}
