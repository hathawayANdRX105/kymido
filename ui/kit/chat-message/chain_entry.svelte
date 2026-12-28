<script lang="ts">
	// 思考链条目分发：按片段类型与工具名选择专属条目组件（独特图标 + 专属面板）。
	// 新增条目只需要在这里登记一个分支并新建一个带自己图标/面板的组件。
	import type { Snippet } from 'svelte'
	import type { ChainRail } from '$kit/chain-of-thought/index.js'
	import type { ChatReasoningPart, ChatTextPart, ChatDetailLoader, ChatToolPart } from './types.js'
	import ReasoningStep from './reasoning_step.svelte'
	import TextStep from './text_step.svelte'
	import ToolStep from './tool_step.svelte'
	import GoalStep from './goal_step.svelte'
	import HelpStep from './help_step.svelte'
	import ContextStep from './context_step.svelte'
	import SessionHistoryStep from './session_history_step.svelte'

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
{:else if part.tool.name === 'goal'}
	<GoalStep {part} {active} {onloaddetail} {rail} />
{:else if part.tool.name === 'help'}
	<HelpStep {part} {active} {onloaddetail} {rail} />
{:else if part.tool.name === 'context'}
	<ContextStep {part} {active} {onloaddetail} {rail} />
{:else if part.tool.name === 'session_history'}
	<SessionHistoryStep {part} {active} {onloaddetail} {rail} />
{:else}
	<ToolStep {part} {active} {onloaddetail} {rail} />
{/if}
