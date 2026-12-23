<script lang="ts">
	// 折叠摘要的最新进度：每种进度只保留一个 blur 入口，不渲染图标或状态点。
	// active 只控制 reasoning 的 Thinking/Thought 前缀；工具摘要与正文摘要保持纯文字。
	import BlurLine from './blur_line.svelte'
	import ReasoningTicker from './reasoning_ticker.svelte'
	import TextTicker from './text_ticker.svelte'
	import { toolContent, toolKind } from './tool_summary.js'
	import type { ChainPart } from './chain_phase.js'

	let { part, active }: { part: ChainPart; active: boolean } = $props()

	// 摘要行紧跟最新进度，切换动画比展开区更快。
	const SUMMARY_TRANSITION_MS = 200

	const toolText = $derived.by(() => {
		if (part.type !== 'tool') return ''
		const content = toolContent(part.tool)
		const kind = toolKind(part.tool)
		return content ? `${kind} · ${content}` : kind
	})
</script>

{#if part.type === 'reasoning'}
	<span class="flex min-w-0 items-center">
		<ReasoningTicker text={part.text} {active} duration={SUMMARY_TRANSITION_MS} />
	</span>
{:else if part.type === 'text'}
	<span class="flex min-w-0 items-center">
		<TextTicker text={part.text} {active} duration={SUMMARY_TRANSITION_MS} />
	</span>
{:else}
	<span class="flex min-w-0 items-center">
		<BlurLine text={toolText} keyValue={toolText} duration={SUMMARY_TRANSITION_MS} />
	</span>
{/if}
