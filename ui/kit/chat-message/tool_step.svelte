<script lang="ts">
	// 工具步骤：摘要行 `种类 · 内容`，展开后查看完整参数与输出。
	import { ChainOfThoughtStep, type ChainRail } from '$kit/chain-of-thought/index.js'
	import { cubicOut } from 'svelte/easing'
	import { blur } from 'svelte/transition'
	import { t } from '$i18n/index.svelte.js'
	import { cn } from '$helper/utils.js'
	import BlurLine from './blur_line.svelte'
	import ChatToolCall from './chat_tool_call.svelte'
	import { toolContent, toolKind } from './tool_summary.js'
	import { toolIconOf } from './tool_icons.js'
	import type { ChatToolCall as ChatToolCallType, ChatDetailLoader, ChatToolPart } from './types.js'

	let {
		part,
		active,
		onloaddetail,
		rail = 'none',
	}: { part: ChatToolPart; active: boolean; onloaddetail?: ChatDetailLoader; rail?: ChainRail } = $props()

	const content = $derived(toolContent(part.tool))

	function statusLabel(tool: ChatToolCallType): string {
		return tool.status === 'running'
			? t('kit.chat.tool.running')
			: tool.status === 'completed'
				? t('kit.chat.tool.completed')
				: t('kit.chat.tool.failed')
	}

	function tone(tool: ChatToolCallType): string {
		return tool.status === 'completed'
			? 'text-success'
			: tool.status === 'failed'
				? 'text-destructive'
				: 'text-latency-orange'
	}
</script>

<!-- 中间态与终态共用同一摘要：命令/路径持续显示，状态点仅表示 running/completed/failed。
     过期不会清空摘要或展开区，完整参数与输出仍可回看。 -->
<ChainOfThoughtStep
	icon={toolIconOf(part.tool)}
	label={toolKind(part.tool)}
	status={active ? 'active' : 'complete'}
	{rail}
	data-entry-kind={part.tool.name}
>
	{#snippet detail()}
		{#if content}
			<span class="shrink-0">·</span>
			<BlurLine text={content} keyValue={content} />
		{/if}
	{/snippet}
	{#snippet trailing()}
		<span class="relative size-1.5 shrink-0" role="img" aria-label={statusLabel(part.tool)}>
			{#key part.tool.status}
				<span
					class={cn('absolute inset-0 rounded-full bg-current', tone(part.tool))}
					transition:blur={{ duration: 300, easing: cubicOut }}
				></span>
			{/key}
		</span>
	{/snippet}
	<ChatToolCall tool={part.tool} {onloaddetail} />
</ChainOfThoughtStep>
