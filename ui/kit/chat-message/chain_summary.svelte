<script lang="ts">
	// 折叠摘要的最新进度：每种进度只保留一个 blur 入口，不渲染图标或状态点。
	// active 只控制 reasoning 的 Thinking/Thought 前缀；工具摘要按产品要求保持纯文字。
	import BlurLine from './blur_line.svelte'
	import ReasoningTicker from './reasoning_ticker.svelte'
	import { toolContent, toolKind } from './tool_summary.js'
	import type { ChatReasoningPart, ChatToolPart } from './types.js'

	let { part, active }: { part: ChatReasoningPart | ChatToolPart; active: boolean } = $props()

	const toolText = $derived.by(() => {
		if (part.type !== 'tool') return ''
		const content = toolContent(part.tool)
		const kind = toolKind(part.tool)
		return content ? `${kind} · ${content}` : kind
	})
</script>

{#if part.type === 'reasoning'}
	<span class="flex min-w-0 items-center">
		<ReasoningTicker text={part.text} {active} />
	</span>
{:else}
	<span class="flex min-w-0 items-center">
		<BlurLine text={toolText} keyValue={toolText} />
	</span>
{/if}
