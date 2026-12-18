<script lang="ts">
	// 工具调用的展开内容：完整参数与输出。
	// command/参数在摘要行合并为单行预览；展开保留完整原始输入与输出。
	// 折叠状态和状态徽标由 ChainOfThoughtStep 独占。
	import { t } from '$i18n/index.svelte.js'
	import { toolDetail, toolInput } from './tool_summary.js'
	import type { ChatToolCall } from './types.js'

	let { tool }: { tool: ChatToolCall } = $props()

	const detail = $derived(toolDetail(tool))
	const input = $derived(toolInput(tool))
</script>

<div class="space-y-2.5 pt-2">
	{#if tool.kind === 'execute' && detail}
		<pre class="w-full rounded-md bg-muted/60 px-2.5 py-2 font-mono text-xs leading-5 [overflow-wrap:anywhere] whitespace-pre-wrap text-muted-foreground">{detail}</pre>
	{:else if input}
		<div class="space-y-1">
			{#if tool.kind !== 'execute'}
				<div class="text-xs font-medium tracking-wide text-muted-foreground uppercase">
					{t('kit.chat.tool.input')}
				</div>
			{/if}
			<pre class="max-h-56 w-full overflow-auto rounded-md bg-muted/60 px-2.5 py-2 font-mono text-xs leading-5 [overflow-wrap:anywhere] whitespace-pre-wrap text-muted-foreground">{input}</pre>
		</div>
	{/if}
	{#if tool.output}
		<div class="space-y-1">
			<div class="text-xs font-medium tracking-wide text-muted-foreground uppercase">
				{t('kit.chat.tool.output')}
			</div>
			<pre
				class="max-h-56 w-full overflow-auto rounded-md bg-muted/60 px-2.5 py-2 font-mono text-xs leading-5 [overflow-wrap:anywhere] whitespace-pre-wrap text-muted-foreground">{tool.output}</pre>
		</div>
	{/if}

</div>