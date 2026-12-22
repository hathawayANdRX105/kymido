<script lang="ts">
	// 消息按顺序扩展在主面板中；滚动归外壳的 main pane viewport 所有。
	// 跟随与收尾状态机在 transcript_scroll.svelte.ts；这里只接线与渲染。
	import { onMount } from 'svelte'
	import { t } from '$i18n/index.svelte.js'
	import { ChatMessage } from '$kit/chat-message/index.js'
	import type { ChatMessageState } from '$kit/chat-message/index.js'
	import { Markdown } from '$kit/markdown/index.js'
	import { useMainPaneScroll } from '$shell/main_pane_scroll.svelte.js'
	import ChatEmptyState from './chat_empty_state.svelte'
	import SessionSkeleton from './session_skeleton.svelte'
	import { TranscriptScroll } from './transcript_scroll.svelte.js'
	import { LoadingCapsule } from '$kit/dot-matrix/index.js'
	import { Spinner } from '$ui/icon/animated/spinner/index.js'

	let {
		messages,
		loading,
		followKey,
		composerHeight,
		hidden = false,
		transitionLoading = false,
		onselect,
		onedit,
		onversion,
	}: {
		messages: ChatMessageState[]
		loading: boolean
		followKey: string
		composerHeight: number
		/** 切换过渡期间透明隐藏并禁用交互。 */
		hidden?: boolean
		/** 隐藏期间在内容区显示加载转圈（只在首次从后端加载时）。 */
		transitionLoading?: boolean
		onselect: (text: string) => void
		/** 编辑用户消息并重新发送。 */
		onedit?: (message: ChatMessageState, text: string) => void
		/** 切换用户消息的分支版本。 */
		onversion?: (message: ChatMessageState, direction: 'prev' | 'next') => void
	} = $props()
	const mainPane = useMainPaneScroll()
	let content = $state<HTMLElement | null>(null)
	const sessionKey = $derived(followKey.split(':')[0])

	// 会话加载分两段：切换后先让骨架展示 320ms，再把真实消息交给 DOM。
	// 消息列表是整体同步渲染的，直接替换会卡住主线程；历史还在请求时 loading 会继续撑住骨架。
	// 骨架最短展示：与页面骨架的 280ms 同量级，胶囊才有可感知的存在时间。
	const SKELETON_HOLD_MS = 320
	let renderedKey = $state<string | null>(null)
	// 过渡隐藏期间不需要骨架：新内容在透明状态下直接渲染，随淡入一起出现。
	const presenting = $derived(hidden || renderedKey === sessionKey)
	const showSkeleton = $derived(!hidden && (loading || !presenting))

	const containerClass = $derived(
		`chat-transcript transition-opacity duration-100 ease-out motion-reduce:transition-none ${
			hidden ? 'pointer-events-none opacity-0' : 'opacity-100'
		}`,
	)

	// 胶囊独立于骨架：骨架退场后再停留 400ms，让加载结束有一个视觉落差。
	let capsuleShown = $state(true)
	$effect(() => {
		if (hidden) {
			capsuleShown = false
			return
		}
		if (showSkeleton) {
			capsuleShown = true
			return
		}
		const timer = setTimeout(() => (capsuleShown = false), 400)
		return () => clearTimeout(timer)
	})
	$effect(() => {
		if (hidden) {
			renderedKey = sessionKey
			return
		}
		if (renderedKey === sessionKey) return
		const timer = setTimeout(() => (renderedKey = sessionKey), SKELETON_HOLD_MS)
		return () => clearTimeout(timer)
	})

	const liveAssistant = $derived.by(() => {
		const last = messages.at(-1)
		return last?.role === 'assistant' && last.status === 'streaming'
	})
	const scroll = new TranscriptScroll({
		viewport: () => mainPane.viewport,
	})

	onMount(() => {
		const viewport = mainPane.viewport
		if (!content || !viewport) return
		return scroll.attach(content, viewport)
	})
	// DOM 更新前保存旧会话的滚动位置；骨架替换后再读就只剩 0。
	$effect.pre(() => scroll.capture(sessionKey))
	$effect(() => {
		if (!scroll.syncFollow(sessionKey, liveAssistant)) scroll.onLiveChange(liveAssistant)
	})
	$effect(() => scroll.syncComposerHeight(composerHeight))
</script>

<div class="flex-[1_0_auto]">
	{#if hidden && transitionLoading}
		<div
			class="pointer-events-none sticky top-[calc(var(--header-height)+1rem)] z-30 flex h-0 justify-center"
			role="status"
			aria-live="polite"
			aria-label={t('chat.loading')}
		>
			<div class="pt-3 text-muted-foreground">
				<Spinner size={20} class="animate-spin" />
			</div>
		</div>
	{/if}
	<div
		class={containerClass}
		role="region"
		aria-label={t('chat.transcript')}
		aria-busy={hidden}
		aria-hidden={hidden}
		inert={hidden}
		data-transcript-state={hidden ? 'hidden' : 'visible'}
	>
		{#if capsuleShown}
			<div class="pointer-events-none sticky top-0 z-30 flex h-0 justify-center">
				<div class="pt-3">
					<LoadingCapsule label={t('chat.loading')} phase={showSkeleton ? 'loading' : 'reveal'} />
				</div>
			</div>
		{/if}
		<div bind:this={content} class="grid">
			{#key sessionKey}
				<div
					class="col-start-1 row-start-1 min-w-0"
				>
					{#if showSkeleton}
						<SessionSkeleton />
					{:else if messages.length === 0}
						<ChatEmptyState {onselect} />
					{:else}
						<div class="mx-auto w-full max-w-3xl px-1 pt-7">
							<div class="flex flex-col gap-8 pb-2">
								{#each messages as message, index (message.id)}
									<div
										class="motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-3 motion-safe:duration-200"
										style:animation-delay={`${Math.min(index * 24, 240)}ms`}
									>
										<ChatMessage
											{message}
											{onedit}
											{onversion}
											collapseWork={scroll.collapseWork && message === messages.at(-1)}
										>
											{#snippet children(source: string)}
												<Markdown {source} />
											{/snippet}
										</ChatMessage>
									</div>
								{/each}
							</div>
						</div>
					{/if}
				</div>
			{/key}
		</div>
	</div>
</div>

