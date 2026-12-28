<script lang="ts">
	// 过程正文步骤：模型在工作过程中的说明文字，与思考、工具一样进入工作记录列表。
	// 摘要行单行播报；展开后查看完整正文（Markdown 渲染入口由消息页传入）。
	// 历史 assistant 正文现在是全文；若条目只带预览（旧记录），展开时按 seq 向后端取全文。
	import type { Snippet } from 'svelte'
	import { ChainOfThoughtStep, type ChainRail } from '$kit/chain-of-thought/index.js'
	import DetailBox from './detail_box.svelte'
	import { EntryDetail } from './entry_detail.svelte.js'
	import TextTicker from './text_ticker.svelte'
	import type { ChatDetailLoader, ChatTextPart } from './types.js'

	let {
		part,
		active,
		children,
		onloaddetail,
		rail = 'none',
	}: {
		part: ChatTextPart
		active: boolean
		children?: Snippet<[string]>
		onloaddetail?: ChatDetailLoader
		rail?: ChainRail
	} = $props()

	// svelte-ignore state_referenced_locally
	const entry = new EntryDetail(part.seq, onloaddetail)
	const shown = $derived(entry.full ?? part.text)

	function onOpenChange(open: boolean): void {
		if (open && part.preview && entry.full == null) void entry.load()
	}
</script>

<ChainOfThoughtStep icon="messages-square" status={active ? 'active' : 'complete'} {onOpenChange} {rail} data-entry-kind="text">
	{#snippet detail()}
		<TextTicker text={part.text} {active} />
	{/snippet}
	<div class="mt-1 max-h-64 overflow-auto rounded-md bg-muted/40 px-2.5 py-2 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
		<DetailBox loading={entry.loading} failed={entry.failed} onretry={() => void entry.load()}>
			{#if children}
				{@render children(shown)}
			{:else}
				<div
					class="text-xs leading-5 whitespace-pre-wrap text-muted-foreground [overflow-wrap:anywhere]"
				>
					{shown}
				</div>
			{/if}
		</DetailBox>
	</div>
</ChainOfThoughtStep>
