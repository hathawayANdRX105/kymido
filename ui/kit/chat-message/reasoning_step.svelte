<script lang="ts">
	// 思考步骤：摘要行播报当前思考，展开后查看完整思考原文。
	// 历史消息的 text 可能只是首行预览：展开时按 seq 向后端取全文。
	import { ChainOfThoughtStep, type ChainRail } from '$kit/chain-of-thought/index.js'
	import DetailBox from './detail_box.svelte'
	import { EntryDetail } from './entry_detail.svelte.js'
	import ReasoningTicker from './reasoning_ticker.svelte'
	import type { ChatDetailLoader, ChatReasoningPart } from './types.js'

	let {
		part,
		active,
		onloaddetail,
		rail = 'none',
	}: {
		part: ChatReasoningPart
		active: boolean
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

<ChainOfThoughtStep icon="brain" status="complete" {onOpenChange} {rail} data-entry-kind="reasoning">
	{#snippet detail()}
		<ReasoningTicker text={part.text} {active} tokens={part.tokens} />
	{/snippet}
	<div
		class="mt-1 max-h-64 overflow-auto rounded-md bg-muted/40 px-2.5 py-2 text-xs leading-5 whitespace-pre-wrap text-muted-foreground [overflow-wrap:anywhere] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
	>
		<DetailBox loading={entry.loading} failed={entry.failed} onretry={() => void entry.load()}>
			{shown}
		</DetailBox>
	</div>
</ChainOfThoughtStep>
