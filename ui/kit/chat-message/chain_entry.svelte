<script lang="ts">
	// 思考链条目分发：按片段类型选择步骤组件。
	import type { Snippet } from 'svelte'
	import type { ChatReasoningPart, ChatTextPart, ChatToolPart } from './types.js'
	import ReasoningStep from './reasoning_step.svelte'
	import TextStep from './text_step.svelte'
	import ToolStep from './tool_step.svelte'

	let {
		part,
		active,
		children,
	}: {
		part: ChatReasoningPart | ChatToolPart | ChatTextPart
		active: boolean
		/** 过程正文的 Markdown 渲染入口（由消息页传入）。 */
		children?: Snippet<[string]>
	} = $props()
</script>

{#if part.type === 'reasoning'}
	<ReasoningStep {part} {active} />
{:else if part.type === 'text'}
	<TextStep {part} {active} {children} />
{:else}
	<ToolStep {part} {active} />
{/if}
