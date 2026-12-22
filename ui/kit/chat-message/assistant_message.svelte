<script lang="ts">
	// 助手消息：工作过程折叠面板 + 正文 + 终态提示 + 复制。
	import type { Snippet } from 'svelte'
	import {
		ChainOfThought,
		ChainOfThoughtContent,
		ChainOfThoughtHeader,
	} from '$kit/chain-of-thought/index.js'
	import { ORB_PHASE_STATE, ThinkingOrb, type OrbPhase } from '$ui/icon/animated/thinking-orb/index.js'
	import { t } from '$i18n/index.svelte.js'
	import ChainEntry from './chain_entry.svelte'
	import ChainSummary from './chain_summary.svelte'
	import ErrorStep from './error_step.svelte'
	import MessageTray from './message_tray.svelte'
	import { MessageTrayState } from './message_tray_state.svelte.js'
	import TextPart from './text_part.svelte'
	import type {
		ChatMessage,
		ChatMessagePart,
		ChatFinalPart,
		ChatReasoningPart,
		ChatTextPart,
		ChatToolPart,
	} from './types.js'

	let {
		message,
		children,
		collapseWork = false,
	}: {
		message: ChatMessage
		children?: Snippet<[string]>
		/** 回合结束时用户不在看会话：强制折叠工作过程。 */
		collapseWork?: boolean
	} = $props()

	// 始终自动折叠：运行中与结束后都默认收起，只有用户主动点击才展开。
	// collapseWork 仍用于用户不在看会话时强制收起。
	let chainOpenChoice = $state<boolean | null>(null)
	const chainOpen = $derived(collapseWork ? false : (chainOpenChoice ?? false))
	// 最后一个片段是否已经显现完毕；完成前不显示复制按钮。
	let revealDone = $state(true)
	const tray = new MessageTrayState()
	// 中间过程（思考/工具）按到达顺序留在工作记录里；回合结束只收起面板，不删除条目。
	// 最终 Markdown 独立渲染在面板外，因此“过期”的过程内容仍可展开回看。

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

	// 消息状态 → 动画阶段；具体动画的映射表在 $ui/icon/animated/thinking-orb/mapping.ts。
	function phaseOf(msg: ChatMessage): OrbPhase {
		if (msg.status === 'error') return 'error'
		if (msg.status === 'stopped') return 'stopped'
		if (msg.status === 'done') return 'done'
		const last = msg.parts.at(-1)
		if (!last) return 'thinking'
		if (last.type === 'tool' && last.tool.status === 'running') return 'tool'
		if (last.type === 'reasoning') return 'reasoning'
		return 'writing'
	}
	const orbState = $derived(ORB_PHASE_STATE[phaseOf(message)])

	// 最后一个 part 是当前进度：运行中为 active，其余为 complete。
	function stepStatus(part: ChatMessagePart): 'complete' | 'active' {
		return message.status === 'streaming' && part === message.parts.at(-1) ? 'active' : 'complete'
	}

	// 与默认折叠相同的开合事件视为程序同步，不固定用户选择。
	function onChainOpenChange(open: boolean): void {
		chainOpenChoice = open ? true : null
	}

	const chainParts = $derived(
		message.parts.filter(
			(part): part is ChatReasoningPart | ChatToolPart =>
				part.type === 'reasoning' || part.type === 'tool',
		),
	)
	const latestPart = $derived(chainParts.at(-1) ?? null)
	const textParts = $derived(
		message.parts.filter((part): part is ChatTextPart => part.type === 'text'),
	)
	const finalParts = $derived(
		message.parts.filter((part): part is ChatFinalPart => part.type === 'final'),
	)
	// 流式期间 final 与 text 可能并存：继续渲染 text 让打字机连续；final 只在不重复时渲染。
	// 回合结束后仍维持旧行为：有 final 就只显示 final，避免同一份内容双渲染。
	const visibleTextParts = $derived(
		message.status === 'streaming' || finalParts.length === 0 ? textParts : [],
	)
	const visibleFinalParts = $derived(
		message.status === 'streaming'
			? finalParts.filter((final) => !textParts.some((text) => text.attemptId === final.attemptId))
			: finalParts,
	)

	// final 与同 attempt 的流式 text 是同一份内容：打字机从已显示的字符数继续，避免整段回退重打。
	function streamedLength(attemptId?: number): number {
		return message.parts.reduce(
			(total, part) =>
				part.type === 'text' && part.attemptId === attemptId ? total + part.text.length : total,
			0,
		)
	}
</script>

<!-- 移动端点面板展开托盘；键盘用户可直接聚焦托盘里的复制按钮。 -->
<!-- svelte-ignore a11y_click_events_have_key_events -->
<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<article class="group min-w-0 space-y-3" data-chat-role="assistant" data-message-id={message.id} onclick={tray.toggle}>
	{#if chainParts.length > 0 || message.status === 'streaming'}
		<ChainOfThought open={chainOpen} onOpenChange={onChainOpenChange}>
			<ChainOfThoughtHeader>
				{#snippet icon()}
					<ThinkingOrb size={32} state={orbState} />
				{/snippet}
				{#if message.status === 'streaming'}
					<span class="flex min-w-0 items-center gap-1 text-left text-xs leading-none">
						{#if latestPart}
							<span class="min-w-0 flex-1 overflow-hidden">
								<ChainSummary
									part={latestPart}
									active={latestPart === message.parts.at(-1)}
								/>
							</span>
						{:else}
							<span class="h-5 min-w-0 flex-1"></span>
						{/if}
						{#if elapsedLabel}
							{#if latestPart}<span class="shrink-0" aria-hidden="true">·</span>{/if}
							<span class="shrink-0 whitespace-nowrap tabular-nums">{elapsedLabel}</span>
						{/if}
					</span>
				{:else}
					<span class="flex min-w-0 items-center gap-1 text-xs leading-none">
						<span class="truncate">{t('kit.chat.worked')}</span>
						{#if elapsedLabel}
							<span class="shrink-0" aria-hidden="true">·</span>
							<span class="shrink-0 tabular-nums">{elapsedLabel}</span>
						{/if}
					</span>
				{/if}
			</ChainOfThoughtHeader>
			{#if chainParts.length > 0}
				<ChainOfThoughtContent>
					{#each chainParts as part (part.id)}
						<ChainEntry {part} active={stepStatus(part) === 'active'} />
					{/each}
				</ChainOfThoughtContent>
			{/if}
		</ChainOfThought>
	{/if}

	{#each visibleTextParts as part (part.id)}
		<TextPart
			{part}
			streaming={message.status === 'streaming' && part === message.parts.at(-1)}
			onReveal={part === message.parts.at(-1) ? (done) => (revealDone = done) : undefined}
			{children}
		/>
	{/each}
	<!-- final 只渲染模型原文：不加标题、标签、提示小字或额外容器。 -->
	{#each visibleFinalParts as part (part.id)}
		<TextPart
			{part}
			resumeFrom={streamedLength(part.attemptId)}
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

	{#if message.text && message.status !== 'streaming' && revealDone}
		<MessageTray
			text={finalParts.length > 0 ? finalParts.map((part) => part.text).join('') : message.text}
			open={tray.open}
		/>
	{/if}
</article>
