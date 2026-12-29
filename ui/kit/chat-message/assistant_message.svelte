<script lang="ts">
	// 助手消息：工作过程折叠面板 + 最终汇报 + 终态提示 + 复制。
	// 工作过程（思考、工具、过程正文）按 goal/focus 分组成折叠列表；只有最终汇报（final）放在面板外。
	import type { Snippet } from 'svelte'
	import { ChainOfThought, ChainOfThoughtContent } from '$kit/chain-of-thought/index.js'
	import { t } from '$i18n/index.svelte.js'
	import ChainHeader from './chain_header.svelte'
	import ChainStats from './chain_stats.svelte'
	import ChainWorkList from './chain_work_list.svelte'
	import ErrorStep from './error_step.svelte'
	import MessageTray from './message_tray.svelte'
	import { MessageTrayState } from './message_tray_state.svelte.js'
	import TextPart from './text_part.svelte'
	import { isAwaitingModel, type ChainPart } from './chain_phase.js'
	import { buildChainWork } from './chain_work.js'
	import type { ChatMessage, ChatFinalPart, ChatDetailLoader } from './types.js'

	let {
		message,
		children,
		collapseWork = false,
		onloaddetail,
	}: {
		message: ChatMessage
		children?: Snippet<[string]>
		/** 回合结束时用户不在看会话：强制折叠工作过程。 */
		collapseWork?: boolean
		/** 展开被截断的工具内容时取全文的入口。 */
		onloaddetail?: ChatDetailLoader
	} = $props()

	// 始终自动折叠：运行中与结束后都默认收起，只有用户主动点击才展开。
	// collapseWork 仍用于用户不在看会话时强制收起。
	let chainOpenChoice = $state<boolean | null>(null)
	const chainOpen = $derived(collapseWork ? false : (chainOpenChoice ?? false))
	// 最后一个片段是否已经显现完毕；完成前不显示复制按钮。
	let revealDone = $state(true)
	const tray = new MessageTrayState()

	// 流式期间本地计时；结束后只展示 Harness 持久化的 elapsedMs，旧历史没有就不显示。
	let now = $state(Date.now())
	let startedAt = $state<number | null>(null)
	$effect(() => {
		if (message.status !== 'streaming') return
		const current = Date.now()
		if (startedAt === null) startedAt = current
		now = current
		const timer = setInterval(() => (now = Date.now()), 1000)
		return () => clearInterval(timer)
	})

	/** `1h24m36s`；0 单位省略，全为 0 时不显示时间。 */
	function formatElapsed(ms: number): string {
		const total = Math.max(0, Math.floor(ms / 1000))
		const hours = Math.floor(total / 3600)
		const minutes = Math.floor((total % 3600) / 60)
		const seconds = total % 60
		return [
			hours > 0 ? `${hours}h` : '',
			minutes > 0 ? `${minutes}m` : '',
			seconds > 0 ? `${seconds}s` : '',
		].join('')
	}
	const elapsedLabel = $derived.by(() => {
		if (message.status === 'streaming') {
			return startedAt === null ? '' : formatElapsed(now - startedAt)
		}
		return message.elapsedMs != null && message.elapsedMs >= 1000
			? formatElapsed(message.elapsedMs)
			: ''
	})

	// 点阵四种样式：running / thinking / tool / blocked。
	// 等待模型输出超过阈值才切到 blocked，避免每个响应开头的短暂等待都闪一下。
	const BLOCKED_DELAY_MS = 2000
	const awaitingModel = $derived(isAwaitingModel(message))
	let stalled = $state(false)
	$effect(() => {
		// message.parts 每次更新都重新计时：有新内容就不再算堵塞。
		void message.parts
		void message.status
		stalled = false
		if (!awaitingModel) return
		const timer = setTimeout(() => (stalled = true), BLOCKED_DELAY_MS)
		return () => clearTimeout(timer)
	})

	// 与默认折叠相同的开合事件视为程序同步，不固定用户选择。
	function onChainOpenChange(open: boolean): void {
		chainOpenChoice = open ? true : null
	}

	const finalParts = $derived(
		message.parts.filter((part): part is ChatFinalPart => part.type === 'final'),
	)
	// 工作记录片段：思考、工具、过程正文按到达顺序排列。
	// 同 attempt 的 text 与 final 是同一份内容（流式末期双发），只保留 final 在下方。
	const chainParts = $derived(
		message.parts.filter(
			(part): part is ChainPart =>
				part.type === 'reasoning' ||
				part.type === 'tool' ||
				(part.type === 'text' &&
					!finalParts.some(
						(final) => final.attemptId !== undefined && final.attemptId === part.attemptId,
					)),
		),
	)
	const work = $derived(buildChainWork(chainParts, message.status))
	const latestPart = $derived(chainParts.at(-1) ?? null)
</script>

<!-- 移动端点面板展开托盘；键盘用户可直接聚焦托盘里的复制按钮。 -->
<!-- svelte-ignore a11y_click_events_have_key_events -->
<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<article class="group min-w-0 space-y-3" data-chat-role="assistant" data-message-id={message.id} onclick={tray.toggle}>
	{#if chainParts.length > 0 || message.status === 'streaming'}
		<ChainOfThought open={chainOpen} onOpenChange={onChainOpenChange}>
			<ChainHeader
				{message}
				{work}
				{elapsedLabel}
				{stalled}
				{latestPart}
				open={chainOpen}
				hasRows={chainParts.length > 0}
			/>
			{#if chainParts.length > 0}
				<ChainOfThoughtContent>
					<ChainWorkList {work} streaming={message.status === 'streaming'} {children} {onloaddetail} />
					<!-- 列表末尾的折叠按钮：滚到底也能直接收起，不用再滚回顶部。 -->
					<button
						type="button"
						class="flex min-h-10 w-full items-center justify-center rounded-md py-1.5 text-xs text-muted-foreground"
						onclick={() => (chainOpenChoice = null)}
					>
						{t('kit.chat.collapse_chain')}
					</button>
				</ChainOfThoughtContent>
			{/if}
		</ChainOfThought>
	{/if}

	<!-- final 只渲染模型原文：不加标题、标签、提示小字或额外容器。 -->
	{#each finalParts as part (part.id)}
		<TextPart
			{part}
			streaming={message.status === 'streaming' && part === message.parts.at(-1)}
			onReveal={part === message.parts.at(-1) ? (done) => (revealDone = done) : undefined}
			{children}
		/>
	{/each}
	{#if message.parts.length === 0 && message.status === 'streaming'}
		<span class="sr-only" role="status">{t('kit.chat.thinking')}</span>
	{/if}

	<!-- 终态提示：错误用与工具步骤一致的可展开面板展示，不进入模型上下文 -->
	{#if message.error}
		<ErrorStep error={message.error} />
	{/if}
	{#if message.status === 'stopped'}
		<p class="text-xs text-muted-foreground">{t('kit.chat.stopped')}</p>
	{:else if message.status === 'max_iters'}
		<p class="text-xs text-muted-foreground">{t('kit.chat.max_iters')}</p>
	{:else if message.status === 'final_missing'}
		<p class="text-xs text-muted-foreground">{t('kit.chat.final_missing')}</p>
	{/if}

	{#if message.status !== 'streaming' && revealDone}
		<!-- 统计与耗时跟随最终回复：放在回复下方、和复制按钮同一行。 -->
		<div class="flex min-w-0 items-center gap-2">
			{#if message.text}
				<MessageTray
					text={finalParts.length > 0 ? finalParts.map((part) => part.text).join('') : message.text}
					open={tray.open}
				/>
			{/if}
			<ChainStats {work} {elapsedLabel} />
		</div>
	{/if}
</article>
