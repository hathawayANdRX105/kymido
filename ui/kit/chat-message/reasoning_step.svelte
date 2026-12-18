<script lang="ts">
	// 思考步骤：摘要行播报当前思考，展开后查看完整思考原文。
	import { ChainOfThoughtStep } from '$kit/chain-of-thought/index.js'
	import ReasoningTicker from './reasoning_ticker.svelte'
	import type { ChatReasoningPart } from './types.js'

	let { part, active }: { part: ChatReasoningPart; active: boolean } = $props()
</script>

<ChainOfThoughtStep icon="brain" status="complete">
	{#snippet detail()}
		<ReasoningTicker text={part.text} {active} />
	{/snippet}
	<div
		class="mt-1 max-h-64 overflow-auto rounded-md bg-muted/40 px-2.5 py-2 text-xs leading-5 whitespace-pre-wrap text-muted-foreground [overflow-wrap:anywhere]"
	>
		{part.text}
	</div>
</ChainOfThoughtStep>
