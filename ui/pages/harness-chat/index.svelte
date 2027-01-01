<script lang="ts" module>
	export const layout = 'fill' as const
</script>

<script lang="ts">
	// Harness 页面：当前选中会话的聊天面板。
	// 会话列表与选择在 sidebar.svelte / session_state.svelte.ts；
	import { onDestroy, onMount } from 'svelte'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { harnessCancelSession, harnessCheckoutSession, harnessEntryDetail, harnessRewindSession } from '$api'
	import type { ChatMessageState } from '$kit/chat-message/index.js'
	import { Button } from '$kit/button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { useMainPaneScroll } from '$shell/main_pane_scroll.svelte.js'
	import { useChrome } from '$shell/chrome.svelte.js'
	import { usePageHeader } from '$shell/page_header.js'
	import { harnessChatStore } from './hooks.svelte.js'
	import { harnessSessionState } from './session_state.svelte.js'
	import { harnessModelState } from './model_state.svelte.js'
	import { transcriptTransition } from './transcript_transition.svelte.js'
	import { dirLabel, estimateUsage } from './view_model.js'
	import PopButton from './dir_pop_button.svelte'
	import ContextMeter from './context_meter.svelte'
	import ChatComposerPanel from './chat_composer_panel.svelte'
	import ChatTranscript from './chat_transcript.svelte'
	const mainPaneScroll = useMainPaneScroll()
	const chrome = useChrome()
	/** 内容层：高度来自内容，是唯一可量的对象。 */
	let composerTrack = $state<HTMLElement | null>(null)
	let composerHeight = $state(0)
	/**
	 * 输入区上沿的渐隐带高度（px）。只留一小条：blur 与压暗在这一条里淡出，
	 * 再往上就完全交还给内容，避免一大块磨砂遮挡。
	 */
	const COMPOSER_VEIL = 28
	onMount(() => {
		// 量内容层而不是裁切外框：外框高度 = 这里的测量结果，
		// 量外框会形成自引用，一旦从 0 开始就再也长不大（输入区被裁没）。
		if (!composerTrack) return
		const observer = new ResizeObserver(([entry]) => {
			composerHeight = Math.ceil(entry.borderBoxSize[0]?.blockSize ?? entry.contentRect.height)
		})
		observer.observe(composerTrack)
		return () => {
			observer.disconnect()
		}
	})
	const pageHeader = usePageHeader()
	const chat = harnessChatStore
	const contextUsage = $derived(estimateUsage(chat.messages))
	const contextMax = $derived(harnessModelState.current?.model.context_window ?? 0)
	let followRequest = $state(0)
	let loadedSessionId: string | null = null

	/** 运行期间提交的消息排队；turn 结束后按序自动发送。 */
	let queued = $state<string[]>([])
	/** 输入框聚焦：打字期间底部区域必须留在原地，不能被滚动让位带走。 */
	let composerFocused = $state(false)

	// 底部区域的常显理由：聚焦、报错、有排队消息时，收起会打断正在做的事。
	// 逐条登记/撤销，任一成立即保持可见。
	$effect(() => {
		if (composerFocused) chrome.hold('composer-focus')
		else chrome.release('composer-focus')
	})
	$effect(() => {
		if (chat.error) chrome.hold('composer-error')
		else chrome.release('composer-error')
	})
	$effect(() => {
		if (queued.length > 0) chrome.hold('composer-queue')
		else chrome.release('composer-queue')
	})
	onDestroy(() => {
		chrome.release('composer-focus')
		chrome.release('composer-error')
		chrome.release('composer-queue')
	})

	let wasRunning = false
	$effect(() => {
		const running = selectedRunning
		if (wasRunning && !running && queued.length > 0) {
			const next = queued.shift()
			if (next) void send(next)
		}
		wasRunning = running
	})

	// 流断开但后端任务仍在跑：单飞轮询会话状态，任务完成后再确认已读并拉取历史。
	$effect(() => {
		if (!selectedRunning || chat.running) return
		const sessionId = harnessSessionState.selectedId
		let stopped = false
		const poll = async (): Promise<void> => {
			while (!stopped) {
				await new Promise((resolve) => setTimeout(resolve, 2000))
				if (stopped) return
				await harnessSessionState.refresh()
				const session = harnessSessionState.selected
				if (!session || session.status !== 'running') {
					if (session && session.session_id === sessionId) {
						await harnessSessionState.acknowledge(session.session_id)
						void chat.load(session.session_id)
					}
					return
				}
			}
		}
		void poll()
		return () => {
			stopped = true
		}
	})

	onMount(() => {
		void harnessSessionState.ensureHomeLoaded()
	})

	const activeCwd = $derived(
		harnessSessionState.creating
			? (harnessSessionState.draftCwd ?? harnessSessionState.homePath)
			: (harnessSessionState.selected?.cwd ?? harnessSessionState.homePath),
	)
	const activeCwdLabel = $derived(activeCwd ? dirLabel(activeCwd) : '')
	const selectedRunning = $derived(
		chat.running || harnessSessionState.selected?.status === 'running',
	)

	async function cancelCurrent(): Promise<void> {
		queued = []
		if (chat.running) {
			chat.cancel()
			return
		}
		const session = harnessSessionState.selected
		if (!session) return
		try {
			await harnessCancelSession(session.session_id)
			// 重载后没有本地 transport：轮询到后端快照离开 running，避免 composer 永久卡在运行态。
			for (let attempt = 0; attempt < 20; attempt += 1) {
				await new Promise((resolve) => setTimeout(resolve, 250))
				await harnessSessionState.refresh()
				if (harnessSessionState.selected?.status !== 'running') break
			}
		} catch (error) {
			chat.error = error instanceof Error ? error.message : String(error)
		}
	}

	$effect(() => {
		if (harnessSessionState.creating) {
			pageHeader.set({ title: t('harness.sessions.create.title'), leading: dirHeaderChip, trailing: contextHeaderChip })
			return
		}
		const session = harnessSessionState.selected
		if (!session) {
			pageHeader.set(null)
			return
		}
		const title =
			session.title ?? formatKey('harness.sessions.untitled', { id: session.session_id })
		pageHeader.set({ title, leading: dirHeaderChip, trailing: contextHeaderChip })
	})

	// 新建草稿态：立即清空消息区并重置 loadedSessionId，保证后续切回既有会话时能重新加载历史。
	$effect(() => {
		if (harnessSessionState.creating) {
			loadedSessionId = null
			chat.clearView()
			return
		}
		const sessionId = harnessSessionState.selectedId
		if (!sessionId) {
			loadedSessionId = null
			chat.clearView()
			return
		}
		if (sessionId === loadedSessionId) return
		loadedSessionId = sessionId
		void chat.load(sessionId)
	})

	onDestroy(() => {
		pageHeader.set(null)
	})

	async function send(text: string): Promise<void> {
		if (selectedRunning) {
			queued.push(text)
			return
		}
		followRequest += 1
		let targetId: string | null = null
		try {
			const session = await harnessSessionState.ensureSession(activeCwd || undefined)
			targetId = session.session_id
			loadedSessionId = session.session_id
			harnessSessionState.markRunning(session.session_id, true)
			await chat.send(text, session.session_id, session.cwd, (stopReason) => {
				if (stopReason === 'end_turn') {
					harnessSessionState.markStopped(session.session_id, 'completed')
				} else if (stopReason === 'failed' || stopReason === 'refusal') {
					harnessSessionState.markStopped(session.session_id, 'failed')
				} else if (stopReason === 'cancelled') {
					harnessSessionState.markStopped(session.session_id, 'cancelled')
				} else if (stopReason === 'max_turn_requests') {
					harnessSessionState.markStopped(session.session_id, 'max_iters')
				} else if (stopReason === 'final_missing') {
					harnessSessionState.markStopped(session.session_id, 'final_missing')
				}
				if (harnessSessionState.selectedId === session.session_id && !harnessSessionState.creating) {
					void harnessSessionState.acknowledge(session.session_id)
					void chat.syncMetadata(session.session_id)
				}
				void harnessSessionState.refresh()
			})
		} catch (error) {
			if (targetId) harnessSessionState.markRunning(targetId, false)
			chat.error = error instanceof Error ? error.message : String(error)
		}
	}
	async function editMessage(message: ChatMessageState, text: string): Promise<void> {
		const session = harnessSessionState.selected
		if (!session || selectedRunning || message.seq == null) return
		followRequest += 1
		try {
			// 退到被编辑消息的父节点，本地丢弃该消息及其后续消息，再发送新文本形成兄弟分支。
			await harnessRewindSession(session.session_id, message.parentSeq ?? 0)
			if (harnessSessionState.selectedId !== session.session_id) return
			if (!chat.truncateFrom(session.session_id, message.id)) {
				// 本地列表没有对应消息时静默对齐一次后端已回退的历史。
				await chat.refresh(session.session_id)
			}
			loadedSessionId = session.session_id
			await send(text)
		} catch (error) {
			chat.error = error instanceof Error ? error.message : String(error)
		}
	}

	/** 展开被截断的历史条目：按 seq 向后端取全文（思考 / 过程正文 / 工具输入输出）。 */
	async function loadEntryDetail(seq: number) {
		const session = harnessSessionState.selected
		if (!session) return null
		return await harnessEntryDetail(session.session_id, seq)
	}

	async function switchVersion(
		message: ChatMessageState,
		direction: 'prev' | 'next',
	): Promise<void> {
		const session = harnessSessionState.selected
		const target = direction === 'prev' ? message.version?.prevSeq : message.version?.nextSeq
		if (!session || target == null || selectedRunning || transcriptTransition.hidden) return
		followRequest += 1
		// 已缓存的分支不需要转圈，也跳过淡出等待，更快出现。
		const cached = chat.branchSnapshot(session.session_id, target) !== null
		const fade = transcriptTransition.hide({ wait: !cached, loading: !cached })
		try {
			// 淡出与 checkout 并行；等淡出完成后再替换消息，重渲染全程不可见。
			const checkout = harnessCheckoutSession(session.session_id, target)
			await Promise.all([fade, checkout])
			await chat.showBranch(session.session_id, target)
			if (harnessSessionState.selectedId === session.session_id) {
				loadedSessionId = session.session_id
			}
			void harnessSessionState.refresh()
		} catch (error) {
			chat.error = error instanceof Error ? error.message : String(error)
		} finally {
			await transcriptTransition.reveal()
		}
	}
</script>

<!-- 顶栏右侧的上下文用量环：数据与旧 composer 行同源。 -->
{#snippet contextHeaderChip()}
	<ContextMeter usage={contextUsage} maxTokens={contextMax} />
{/snippet}

<!-- 顶栏第二行的目录选择器：在目录内选择后确认即回到草稿态；结构与 composer 时代的 chip 一致。 -->
{#snippet dirHeaderChip()}
	<PopButton
		triggerClass="max-w-[12rem] min-w-0 justify-start px-0 text-xs font-normal leading-none hover:text-foreground"
		triggerTitle={activeCwd || activeCwdLabel}
		triggerTestid="harness-composer-dir-btn"
		initialPath={activeCwd}
		onConfirm={(path) => {
			if (!harnessSessionState.creating) harnessSessionState.startCreate()
			harnessSessionState.setDraftCwd(path)
		}}
	/>
{/snippet}

<div class="chat-page flex min-h-full flex-col">
	<ChatTranscript
		messages={chat.messages}
		loading={chat.loading}
		followKey={`${harnessSessionState.creating ? 'draft' : harnessSessionState.selectedId}:${followRequest}`}
		composerHeight={composerHeight}
		hidden={transcriptTransition.hidden}
		transitionLoading={transcriptTransition.loading}
		onselect={send}
		onedit={editMessage}
		onversion={switchVersion}
		onloaddetail={loadEntryDetail}
	/>
	<!-- 最新内容与输入框之间留两行：内容接近输入框时自然停在它的上方。 -->
	<div aria-hidden="true" class="h-10 shrink-0"></div>
	<!-- 回到底部锚点：独立一层、底部居中，浮层让位时仍然可用。
	     零高度的一行，按钮向上溢出，占位为 0，因此不改变滚动高度；
	     停靠高度由实测 composerHeight 与浮层补间插值：输入区在位时贴其上方，
	     滑出后落到安全区上方，随同一个补间上下移动而不跳动。 -->
	<div
		class="scroll-anchor-layer sticky z-20 shrink-0"
		style:--composer-height={`${composerHeight}px`}
		style:bottom={`calc(${chrome.presence.current * composerHeight}px + 0.75rem)`}
		style:opacity={chrome.anchorVisible ? 1 : 0}
		aria-hidden={!chrome.anchorVisible}
	>
		<Button
			variant="outline"
			size="icon"
			class="anchor-button pointer-events-auto size-9 rounded-lg border-0 bg-transparent text-foreground hover:bg-transparent hover:text-foreground dark:border-0 dark:bg-transparent dark:hover:bg-transparent"
			onclick={(event) => {
				// 点完就把焦点交回去：否则按钮会一直挂着 focus-visible 环，
				// 之后滑动页面看起来像“按钮被按住不放”。
				event.currentTarget.blur()
				mainPaneScroll.scrollToBottom()
			}}
			tabindex={chrome.anchorVisible ? undefined : -1}
			aria-label={t('chat.scroll_to_bottom')}
			title={t('chat.scroll_to_bottom')}
		>
			<Icon name="arrow-down" size={15} />
		</Button>
	</div>

	<div aria-hidden="true" class="shrink-0" style:height={`${composerHeight}px`}></div>
	<!-- 底部区域：sticky 贴底。浮层让位时只动内层（下滑并被外层裁掉），
	     外层高度跟着实测内容走、不随让位改变，因此 scrollHeight 与
	     “是否贴底”的判断都不会因收起而抖动。
	     上沿的一条渐隐带自下而上由深到浅：压暗与模糊都收在这一条里，
	     越往上越透，到顶端完全让给对话内容。 -->
	<div
		class="chat-composer-footer sticky bottom-0 z-10 shrink-0"
		style:--composer-height={`${composerHeight}px`}
		style:--composer-veil={`${COMPOSER_VEIL}px`}
		aria-hidden={!chrome.visible}
		inert={!chrome.visible || undefined}
	>
		<div
			class="chat-composer-scrim"
			style:opacity={chrome.presence.current}
			aria-hidden="true"
		></div>
		<div class="chat-composer-clip">
			<div
				bind:this={composerTrack}
				class="chat-composer-track"
				style:opacity={chrome.presence.current}
				style:transform={`translate3d(0, ${(1 - chrome.presence.current) * 100}%, 0)`}
			>
				<div class="relative mx-auto w-full max-w-3xl">
					<ChatComposerPanel
						running={selectedRunning}
						error={chat.error}
						onsubmit={send}
						oncancel={() => void cancelCurrent()}
						queued={queued}
						onRemoveQueued={(i) => queued.splice(i, 1)}
						onfocuschange={(focused) => (composerFocused = focused)}
					/>
				</div>
			</div>
		</div>
	</div>
</div>
<style>
	.chat-page {
		position: relative;
	}
	/* 回到底部锚点：与输入区同列的悬浮层。高度 0，按钮向上溢出，占位为 0，
	   因此不改变滚动高度；停靠高度由 --composer-height 与浮层补间一起插值：
	   输入区在位时贴其上方，滑出后落到安全区上方。 */
	.scroll-anchor-layer {
		height: 0;
		display: flex;
		justify-content: center;
		align-items: flex-end;
		pointer-events: none;
		transition: opacity 120ms ease-out;
	}
	/* 锚点按钮：圆角方形（不是胶囊）。已撤掉背景模糊，只剩半透明底 + 渐变，
	   上下各一条白色亮边（inset 1px 高光）做出上下反差：
	   上缘更亮、下缘稍柔，夜间刻意压得很淡。
	   箭头用前景色：深色主题白、浅色主题黑，不掺灰。
	   不加 border 描边；点完 onclick 主动失焦，滑动页面时不会再挂 focus 环。 */
	:global(.anchor-button) {
		position: relative;
		overflow: hidden;
		color: var(--foreground);
		background-color: color-mix(in srgb, var(--card) 82%, transparent);
		background-image: linear-gradient(
			to bottom,
			rgb(255 255 255 / 0.12) 0%,
			rgb(255 255 255 / 0) 50%,
			rgb(255 255 255 / 0.07) 100%
		);
		box-shadow:
			inset 0 1px 0 rgb(255 255 255 / 0.26),
			inset 0 -1px 0 rgb(255 255 255 / 0.12),
			0 10px 24px -14px rgb(0 0 0 / 0.75);
	}
	/* 白天（浅色主题）：底色是半透明的灰白（比纯白暗一档，才在亮底上显形），
	   上下各压一条纯白亮边做反差；箭头用近黑保证可读；仍然不用描边。 */
	:global([data-theme='light']) :global(.anchor-button) {
		background-color: color-mix(in srgb, var(--foreground) 16%, rgb(255 255 255 / 0.8));
		background-image: linear-gradient(
			to bottom,
			rgb(255 255 255 / 0.95) 0%,
			rgb(255 255 255 / 0.25) 55%,
			rgb(255 255 255 / 0.8) 100%
		);
		box-shadow:
			inset 0 1px 0 rgb(255 255 255 / 1),
			inset 0 -1px 0 rgb(255 255 255 / 0.85),
			0 1px 2px rgb(0 0 0 / 0.08),
			0 8px 18px -12px rgb(0 0 0 / 0.28);
	}
	/* 箭头不参与模糊与透明：图标层单独提到上层，始终清晰可读。 */
	:global(.anchor-button) :global(svg) {
		position: relative;
		z-index: 1;
	}
	.chat-composer-footer {
		/* 外层只是定位容器，不加高度与裁切：贴底与滚动高度由占位 spacer 决定，
		   输入区自己不改变 scrollHeight，收起时也不会把任何尺寸反馈回测量。 */
		margin-top: calc(-1 * var(--composer-height));
		background-color: transparent;
		pointer-events: none;
	}
	/* 底部渐隐带：就是 composer 背后那条「靠近底边实、越往上越透明」的
	   渐变遮罩，宽度铺满视口、高度等于输入区高度。
	   这层只做遮盖与过渡，不含任何模糊。
	   白天与黑夜各一套渐变：夜间用深色 background 逐级压暗，白天用
	   纯白逐级提亮，两边都在 composer 顶部之前刚好化到全透明。 */
	.chat-composer-scrim {
		position: absolute;
		left: 50%;
		/* 横向铺满整个主面板（整页宽），而不是只盖住内容列：取视口宽并居中，
		   超出的那部分交给滚动容器的 overflow-x: clip 裁掉。 */
		width: 100vw;
		transform: translateX(-50%);
		bottom: 0;
		height: var(--composer-height);
		pointer-events: none;
		background-image: linear-gradient(
			to top,
			color-mix(in srgb, var(--background) 96%, transparent) 0%,
			color-mix(in srgb, var(--background) 86%, transparent) 40%,
			color-mix(in srgb, var(--background) 46%, transparent) 76%,
			transparent 100%
		);
		transition: opacity 120ms ease-out;
	}
	/* 白天：纯白从底部实色向上淡出，比夜间多留一点中段覆盖，
	   让浅色内容在输入区上方也干净地融进白色。 */
	:global([data-theme='light']) .chat-composer-scrim {
		background-image: linear-gradient(
			to top,
			var(--background) 0%,
			color-mix(in srgb, var(--background) 88%, transparent) 42%,
			color-mix(in srgb, var(--background) 52%, transparent) 78%,
			transparent 100%
		);
	}
	/* 裁切只服务让位动画：滑动期间内容会被推到底部之下，裁掉才不会越界。
	   测量的是内层内容层（.chat-composer-track），与外层高度无关。
	   抬到渐隐带之上：渐隐带是绝对定位、会盖住静态内容，不抬起来
	   输入框和按钮就会被那层底罩住。 */
	.chat-composer-clip {
		position: relative;
		z-index: 1;
		overflow: hidden;
	}
	/* 让位只动内层：transform 走合成层，不触发重排；外层高度不变，
	   因此对话区底边与“是否贴底”的判断都不随收起而跳动。
	   这里刻意不写 will-change：它会新建 backdrop root，让 composer 自己的
	   backdrop-filter 只看到这层空壳、模糊到空气上（玻璃效果因此失效）。 */
	.chat-composer-track {
		transition:
			opacity 120ms ease-out,
			transform 240ms cubic-bezier(0.32, 0.72, 0, 1);
	}
	/* 只有输入区外框本身可点（里面的输入框、按钮随之继承）；透明包裹层
	   保持穿透，不再当蒙版挡住背后会话里的按钮。排队行、错误条等
	   在 chat_composer_panel 里自带 pointer-events-auto。 */
	.chat-composer-footer :global(.composer-beam) {
		pointer-events: auto;
	}
	@media (max-width: 767px) {
		.chat-composer-footer {
			/* Harness 页隐藏主导航 dock，输入区直接贴底。 */
			bottom: env(safe-area-inset-bottom);
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.chat-composer-track,
		.chat-composer-scrim,
		.scroll-anchor-layer {
			transition: none;
		}
	}
</style>

