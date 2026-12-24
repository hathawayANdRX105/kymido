<script lang="ts">
	// 过程正文步骤：模型在工作过程中的说明文字，与思考、工具一样进入工作记录列表。
	// 摘要行单行播报；展开后查看完整正文（Markdown 渲染入口由消息页传入）。
	// 历史消息的 text 可能只是首行预览：展开时按 seq 向后端取全文。
	import type { Snippet } from 'svelte'
	import { ChainOfThoughtStep } from '$kit/chain-of-thought/index.js'
	import DetailBox from './detail_box.svelte'
	import TextTicker from './text_ticker.svelte'
	import type { ChatDetailLoader, ChatTextPart } from './types.js'

	let {
		part,
		active,
		children,
		onloaddetail,
	}: {
		part: ChatTextPart
		active: boolean
		children?: Snippet<[string]>
		onloaddetail?: ChatDetailLoader
	} = $props()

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

<ChainOfThoughtStep icon="messages-square" status={active ? 'active' : 'complete'} {onOpenChange}>
	{#snippet detail()}
		<TextTicker text={part.text} {active} />
	{/snippet}
	<div class="mt-1 max-h-64 overflow-auto rounded-md bg-muted/40 px-2.5 py-2 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
		<DetailBox {loading} {failed} onretry={() => void load()}>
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
