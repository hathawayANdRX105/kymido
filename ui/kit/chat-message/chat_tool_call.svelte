<script lang="ts">
	// 工具调用的展开内容：输入在上、输出在下，装在同一个面板里。
	// 输入按参数条目分行（过长折行），文字比输出亮一档（text-foreground vs text-foreground/70，
	// 深浅两套主题都保持“输入更醒目”的层级且过 AA 对比）；折叠状态和状态徽标由 ChainOfThoughtStep 独占。
	import { cn } from '$helper/utils.js'
	import { toolInputText } from './tool_summary.js'
	import type { ChatToolCall } from './types.js'

	let { tool }: { tool: ChatToolCall } = $props()

	const input = $derived(toolInputText(tool))
</script>

{#if input || tool.output}
	<div class="pt-2">
		<div class="flex w-full min-w-0 flex-col overflow-hidden rounded-md bg-muted/60">
			{#if input}
				<pre
					class="max-h-56 w-full overflow-auto px-2.5 py-2 font-mono text-xs leading-5 [overflow-wrap:anywhere] whitespace-pre-wrap text-foreground">{input}</pre>
			{/if}
			{#if tool.output}
				<pre
					class={cn(
						'max-h-56 w-full overflow-auto px-2.5 py-2 font-mono text-xs leading-5 [overflow-wrap:anywhere] whitespace-pre-wrap text-foreground/70',
						input && 'border-t border-border',
					)}>{tool.output}</pre>
			{/if}
		</div>
	</div>
{/if}
