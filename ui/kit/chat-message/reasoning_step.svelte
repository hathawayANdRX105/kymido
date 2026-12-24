<script lang="ts">
	// 思考步骤：摘要行播报当前思考，展开后查看完整思考原文。
	// 历史消息的 text 可能只是首行预览：展开时按 seq 向后端取全文。
	import { ChainOfThoughtStep } from '$kit/chain-of-thought/index.js'
	import DetailBox from './detail_box.svelte'
	import ReasoningTicker from './reasoning_ticker.svelte'
	import type { ChatDetailLoader, ChatReasoningPart } from './types.js'

	let {
		part,
		active,
		onloaddetail,
	}: { part: ChatReasoningPart; active: boolean; onloaddetail?: ChatDetailLoader } = $props()

	let full = $state<string | null>(null)
	let loading = $state(false)
	let failed = $state(false)

	const shown = $derived(full ?? part.text)

	async function load(): Promise<void> {
		if (loading || part.seq == null || !onloaddetail) return
		loading = true
		failed = false
		try {
			const detail = await onloaddetail(part.seq)
			if (detail?.text != null) full = detail.text
			else failed = true
		} catch {
			failed = true
		} finally {
			loading = false
		}
	}

	function onOpenChange(open: boolean): void {
		if (open && part.preview && full == null) void load()
	}
</script>

<ChainOfThoughtStep icon="brain" status="complete" {onOpenChange}>
	{#snippet detail()}
		<ReasoningTicker text={part.text} {active} tokens={part.tokens} />
	{/snippet}
	<div
		class="mt-1 max-h-64 overflow-auto rounded-md bg-muted/40 px-2.5 py-2 text-xs leading-5 whitespace-pre-wrap text-muted-foreground [overflow-wrap:anywhere] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
	>
		<DetailBox {loading} {failed} onretry={() => void load()}>
			{shown}
		</DetailBox>
	</div>
</ChainOfThoughtStep>
