<script lang="ts">
	// 过程正文步骤：模型在工作过程中的说明文字，与思考、工具一样进入工作记录列表。
	// 摘要行单行播报；展开后查看完整正文（Markdown 渲染入口由消息页传入）。
	import type { Snippet } from 'svelte'
	import { ChainOfThoughtStep } from '$kit/chain-of-thought/index.js'
	import TextTicker from './text_ticker.svelte'
	import type { ChatTextPart } from './types.js'

	let {
		part,
		active,
		children,
	}: {
		part: ChatTextPart
		active: boolean
		children?: Snippet<[string]>
	} = $props()
</script>

<ChainOfThoughtStep icon="messages-square" status={active ? 'active' : 'complete'}>
	{#snippet detail()}
		<TextTicker text={part.text} {active} />
	{/snippet}
	<div class="mt-1 max-h-64 overflow-auto rounded-md bg-muted/40 px-2.5 py-2">
		{#if children}
			{@render children(part.text)}
		{:else}
			<div class="text-xs leading-5 whitespace-pre-wrap text-muted-foreground [overflow-wrap:anywhere]">
				{part.text}
			</div>
		{/if}
	</div>
</ChainOfThoughtStep>
