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
	let composerElement = $state<HTMLElement | null>(null)
	let composerHeight = $state(0)
	onMount(() => {
		if (!composerElement) return
		const observer = new ResizeObserver(([entry]) => {
			composerHeight = Math.ceil(entry.borderBoxSize[0]?.blockSize ?? entry.contentRect.height)
		})
		observer.observe(composerElement)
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

<!-- 输入框上方的回到底部锚点：只在离开底部时出现，随输入框高度一起上移。 -->
{#snippet scrollAnchor()}
	{#if !mainPaneScroll.atBottom}
		<Button
			variant="outline"
			size="icon"
			class="size-8 rounded-full border-border/70 bg-background/90 text-muted-foreground shadow-lg backdrop-blur hover:text-foreground"
			onclick={() => mainPaneScroll.scrollToBottom()}
			aria-label={t('chat.scroll_to_bottom')}
			title={t('chat.scroll_to_bottom')}
		>
			<Icon name="arrow-down" size={15} />
		</Button>
	{/if}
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
	<div aria-hidden="true" class="shrink-0" style:height={`${composerHeight}px`}></div>
	<div
		bind:this={composerElement}
		class="chat-composer-footer sticky bottom-0 z-10 shrink-0"
		style:--composer-height={`${composerHeight}px`}
	>
		<div class="relative mx-auto w-full max-w-3xl">
			<ChatComposerPanel
				running={selectedRunning}
				error={chat.error}
				anchor={scrollAnchor}
				onsubmit={send}
				oncancel={() => void cancelCurrent()}
				queued={queued}
				onRemoveQueued={(i) => queued.splice(i, 1)}
			/>
		</div>
	</div>
</div>
<style>
	.chat-page {
		position: relative;
	}
	.chat-composer-footer {
		margin-top: calc(-1 * var(--composer-height));
		/* 透明：输入区自己有不透明背景与模糊，底部不再遮住对话内容。 */
		background-color: transparent;
		pointer-events: none;
	}
	/* 只有输入区外框本身可点（里面的输入框、按钮随之继承）；透明包裹层
	   保持穿透，不再当蒙版挡住背后会话里的按钮。锚点按钮、排队行等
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
</style>

