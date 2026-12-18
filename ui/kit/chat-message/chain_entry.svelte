<script lang="ts">
	// 思考链条目分发：按片段类型选择步骤组件。
	import type { ChatReasoningPart, ChatToolPart } from './types.js'
	import ReasoningStep from './reasoning_step.svelte'
	import ToolStep from './tool_step.svelte'

	let { part, active }: { part: ChatReasoningPart | ChatToolPart; active: boolean } = $props()
</script>

{#if part.type === 'reasoning'}
	<ReasoningStep {part} {active} />
{:else}
	<ToolStep {part} {active} />
{/if}
