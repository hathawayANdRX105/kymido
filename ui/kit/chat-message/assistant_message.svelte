<script lang="ts">
	// 助手消息：工作过程折叠面板 + 最终汇报 + 终态提示 + 复制。
	// 工作过程（思考、工具、过程正文）全部进入折叠列表；只有最终汇报（final）放在面板外。
	import type { Snippet } from 'svelte'
	import {
		ChainOfThought,
		ChainOfThoughtContent,
		ChainOfThoughtHeader,
	} from '$kit/chain-of-thought/index.js'
	import { StateMatrix, type MatrixEffect } from '$kit/dot-matrix/index.js'
	import { Icon, type IconName } from '$ui/icon/index.js'
	import { t, formatKey } from '$i18n/index.svelte.js'
	import ChainEntry from './chain_entry.svelte'
	import ChainSummary from './chain_summary.svelte'
	import ErrorStep from './error_step.svelte'
	import MessageTray from './message_tray.svelte'
	import { MessageTrayState } from './message_tray_state.svelte.js'
	import RollingNumber from './rolling_number.svelte'
	import TextPart from './text_part.svelte'
	import {
		chainCountsOf,
		chainPhaseOf,
		isAwaitingModel,
		isChainPartActive,
		type ChainPart,
	} from './chain_phase.js'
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
	// 中间过程（思考/工具/过程正文）按到达顺序留在工作记录里；回合结束只收起面板，不删除条目。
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

	// 点阵状态：直接跟 chainPhaseOf（thinking / coding / writing / searching）。
	// 等待首包超过阈值才真亮 searching（雷达扫），因为大多数响应开头只有很短的空白。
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
	const matrixEffect = $derived.by((): MatrixEffect => {
		const phase = chainPhaseOf(message)
		if (phase !== 'searching') return phase
		// 还没到阈值：先当作 thinking 过渡（避免每个响应开头都闪一下 searching）。
		return stalled ? 'searching' : 'thinking'
	})

	// 工作过程统计：思考块与工具调用各按到达顺序计数；失败的工具调用单独累计。
	const counts = $derived(chainCountsOf(message))

	// 行 1 的统计项：图标与数值一组，组与组之间用折叠列表同款圆点（·）隔开。
	type StatItem = { key: string; icon: IconName; value: number; label: string; tone?: string }
	const stats = $derived.by(() => {
		const items: StatItem[] = []
		if (counts.reasoning > 0) {
			items.push({
				key: 'reasoning',
				icon: 'brain',
				value: counts.reasoning,
				label: formatKey('kit.chat.think_count', { n: counts.reasoning }),
			})
		}
		if (counts.tools > 0) {
			items.push({
				key: 'tool',
				icon: 'wrench',
				value: counts.tools,
				label: formatKey('kit.chat.tool_count', { n: counts.tools }),
			})
		}
		if (counts.failedTools > 0) {
			items.push({
				key: 'tool-failed',
				icon: 'alert-circle',
				value: counts.failedTools,
				label: formatKey('kit.chat.tool_failed_count', { n: counts.failedTools }),
				tone: 'text-destructive',
			})
		}
		return items
	})

	// 展开列表里的条目是否仍在进行中（与第二行摘要同一口径）。
	function stepStatus(part: ChainPart): 'complete' | 'active' {
		return isChainPartActive(message, part) ? 'active' : 'complete'
	}

	// 与默认折叠相同的开合事件视为程序同步，不固定用户选择。
	function onChainOpenChange(open: boolean): void {
		chainOpenChoice = open ? true : null
	}

	const finalParts = $derived(
		message.parts.filter((part): part is ChatFinalPart => part.type === 'final'),
	)
	// 工作记录列表：思考、工具、过程正文按到达顺序排列。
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
	const latestPart = $derived(chainParts.at(-1) ?? null)
</script>

<!-- 移动端点面板展开托盘；键盘用户可直接聚焦托盘里的复制按钮。 -->
<!-- svelte-ignore a11y_click_events_have_key_events -->
<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<article class="group min-w-0 space-y-3" data-chat-role="assistant" data-message-id={message.id} onclick={tray.toggle}>
	{#if chainParts.length > 0 || message.status === 'streaming'}
		<ChainOfThought open={chainOpen} onOpenChange={onChainOpenChange}>
			<!-- 头部：两行结构，整块都是折叠触发器，字号与展开列表一致。
				行 1（信息行）：点阵（仅运行中）+ 思考数 + 工具数 + 失败工具数 + 耗时。
				行 2（进度行）：仅运行中显示最新进度；结束后只剩行 1。 -->
			<ChainOfThoughtHeader>
				<span class="flex min-w-0 flex-1 flex-col gap-1 text-left text-sm">
					<!-- 行 1：点阵（仅运行中）+ 统计项（圆点间隔）+ 耗时 -->
					<span class="flex min-w-0 items-center gap-2 leading-5">
						{#if message.status === 'streaming'}
							<StateMatrix kind={matrixEffect} size={20} speed={1.1} />
						{/if}
						{#each stats as stat, index (stat.key)}
							{#if index > 0}
								<span class="shrink-0" aria-hidden="true">·</span>
							{/if}
							<span class="flex shrink-0 items-center gap-1" data-chain-stats>
								<Icon
									name={stat.icon}
									size={16}
									class="size-4 {stat.tone ?? 'text-muted-foreground/80'}"
								/>
								<RollingNumber
									value={stat.value}
									label={stat.label}
									class={stat.tone}
								/>
							</span>
						{/each}
						<!-- 统计为空又无耗时时（如只有过程正文的回合）：回退成文字标签，保证头部有名称、能展开。 -->
						{#if message.status !== 'streaming' && stats.length === 0 && !elapsedLabel}
							<span class="shrink-0">{t('kit.chat.chain')}</span>
						{/if}
						{#if elapsedLabel}
							<span class="ml-auto shrink-0 whitespace-nowrap tabular-nums">{elapsedLabel}</span>
						{/if}
					</span>
					<!-- 行 2：最新进度（仅运行中）。按片段 id 重新挂载，新条目到达时立即换新。 -->
					{#if message.status === 'streaming' && latestPart}
						<span class="block min-w-0 truncate leading-5" data-chain-progress>
							{#key latestPart.id}
								<ChainSummary
									part={latestPart}
									active={isChainPartActive(message, latestPart)}
								/>
							{/key}
						</span>
					{/if}
				</span>
			</ChainOfThoughtHeader>
			{#if chainParts.length > 0}
				<ChainOfThoughtContent>
					{#each chainParts as part (part.id)}
						<ChainEntry {part} active={stepStatus(part) === 'active'} {onloaddetail}>
							{children}
						</ChainEntry>
					{/each}
					<!-- 列表末尾的折叠按钮：滚到底也能直接收起，不用再滚回顶部。 -->
					<button
						type="button"
						class="flex w-full items-center justify-center rounded-md py-1.5 text-xs text-muted-foreground"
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

	{#if message.text && message.status !== 'streaming' && revealDone}
		<MessageTray
			text={finalParts.length > 0 ? finalParts.map((part) => part.text).join('') : message.text}
			open={tray.open}
		/>
	{/if}
</article>
