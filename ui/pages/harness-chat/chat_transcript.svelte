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

	let {
		messages,
		loading,
		followKey,
		composerHeight,
		onselect,
	}: {
		messages: ChatMessageState[]
		loading: boolean
		followKey: string
		composerHeight: number
		onselect: (text: string) => void
	} = $props()
	const mainPane = useMainPaneScroll()
	let content = $state<HTMLElement | null>(null)
	const sessionKey = $derived(followKey.split(':')[0])

	// 会话加载分两段：切换后先让骨架展示 320ms，再把真实消息交给 DOM。
	// 消息列表是整体同步渲染的，直接替换会卡住主线程；历史还在请求时 loading 会继续撑住骨架。
	// 骨架最短展示：与页面骨架的 280ms 同量级，胶囊才有可感知的存在时间。
	const SKELETON_HOLD_MS = 320
	let renderedKey = $state<string | null>(null)
	const presenting = $derived(renderedKey === sessionKey)
	const showSkeleton = $derived(loading || !presenting)

	// 胶囊独立于骨架：骨架退场后再停留 400ms，让加载结束有一个视觉落差。
	let capsuleShown = $state(true)
	$effect(() => {
		if (showSkeleton) {
			capsuleShown = true
			return
		}
		const timer = setTimeout(() => (capsuleShown = false), 400)
		return () => clearTimeout(timer)
	})
	$effect(() => {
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

<div class="chat-transcript flex-[1_0_auto]" role="region" aria-label={t('chat.transcript')}>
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

