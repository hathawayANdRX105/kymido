<script lang="ts">
	// 任务状态 / 工具面工具条目的公共外框：独特图标 + 摘要行 + 完整参数/输出面板。
	// 各条目的特有面板由包装组件决定是否换成专用面板，这里保留统一的展开内容。
	import { ChainOfThoughtStep, type ChainRail } from '$kit/chain-of-thought/index.js'
	import { cubicOut } from 'svelte/easing'
	import { blur } from 'svelte/transition'
	import { t } from '$i18n/index.svelte.js'
	import { cn } from '$helper/utils.js'
	import BlurLine from './blur_line.svelte'
	import ChatToolCall from './chat_tool_call.svelte'
	import { toolContent, toolKind } from './tool_summary.js'
	import type { IconName } from '$ui/icon/index.js'
	import type { ChatDetailLoader, ChatToolCall as ChatToolCallType, ChatToolPart } from './types.js'

	let {
		part,
		active,
		icon,
		label,
		entryKind,
		onloaddetail,
		rail = 'none',
	}: {
		part: ChatToolPart
		active: boolean
		icon: IconName
		label: string
		entryKind: string
		onloaddetail?: ChatDetailLoader
		rail?: ChainRail
	} = $props()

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

<div data-entry-kind={entryKind} class="contents">
	<ChainOfThoughtStep icon={icon} label={label} status={active ? 'active' : 'complete'} {rail}>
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
</div>
