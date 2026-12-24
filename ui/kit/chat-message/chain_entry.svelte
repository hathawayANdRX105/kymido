<script lang="ts">
	// 思考链条目分发：按片段类型选择步骤组件。
	import type { Snippet } from 'svelte'
	import type { ChatReasoningPart, ChatTextPart, ChatDetailLoader, ChatToolPart } from './types.js'
	import ReasoningStep from './reasoning_step.svelte'
	import TextStep from './text_step.svelte'
	import ToolStep from './tool_step.svelte'

	let {
		part,
		active,
		children,
		onloaddetail,
	}: {
		part: ChatReasoningPart | ChatToolPart | ChatTextPart
		active: boolean
		/** 过程正文的 Markdown 渲染入口（由消息页传入）。 */
		children?: Snippet<[string]>
		/** 展开被截断的历史内容时按 seq 取全文的入口。 */
		onloaddetail?: ChatDetailLoader
	} = $props()
</script>

{#if part.type === 'reasoning'}
	<ReasoningStep {part} {active} {onloaddetail} />
{:else if part.type === 'text'}
	<TextStep {part} {active} {children} {onloaddetail} />
{:else}
	<ToolStep {part} {active} {onloaddetail} />
{/if}
