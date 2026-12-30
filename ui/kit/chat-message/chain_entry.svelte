<script lang="ts">
	// 思考链条目分发：按片段类型分流——思考、过程正文各有自己的条目，
	// 其余一律是工具条目，走统一的 ToolStep（独特字形由 toolIconOf 按工具名决定）。
	// 新增带专属图标的工具不需要新组件：在 toolIconOf 登记图标即可。
	import type { Snippet } from 'svelte'
	import type { ChainRail } from '$kit/chain-of-thought/index.js'
	import type { ChatReasoningPart, ChatTextPart, ChatDetailLoader, ChatToolPart } from './types.js'
	import ReasoningStep from './reasoning_step.svelte'
	import TextStep from './text_step.svelte'
	import ToolStep from './tool_step.svelte'

	let {
		part,
		active,
		children,
		onloaddetail,
		rail = 'none',
	}: {
		part: ChatReasoningPart | ChatToolPart | ChatTextPart
		active: boolean
		/** 过程正文的 Markdown 渲染入口（由消息页传入）。 */
		children?: Snippet<[string]>
		/** 展开被截断的历史内容时按 seq 取全文的入口。 */
		onloaddetail?: ChatDetailLoader
		/** 本条目在所在列表里的竖直导轨段（chainRailAt 计算）；单项为 none。 */
		rail?: ChainRail
	} = $props()
</script>

{#if part.type === 'reasoning'}
	<ReasoningStep {part} {active} {onloaddetail} {rail} />
{:else if part.type === 'text'}
	<TextStep {part} {active} {children} {onloaddetail} {rail} />
{:else}
	<ToolStep {part} {onloaddetail} {rail} />
{/if}
