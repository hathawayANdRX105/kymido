<script lang="ts">
	// 工具调用的展开内容：输入在上、输出在下，装在同一个面板里。
	// 输入按参数条目分行（过长折行），文字比输出亮一档（text-foreground vs text-foreground/70）。
	// 折叠态只显示前 7 行（输入、输出相同）；历史消息只带预览，
	// 点「还有 N 行」后的展开文字按钮（ActionIcon）时才向后端取全文，加载中按钮里转圈。
	import { cn } from '$helper/utils.js'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { ActionIcon } from '$kit/action-icon/index.js'
	import { Spinner } from '$ui/icon/animated/spinner/index.js'
	import { previewLines, splitLines, toolInputText } from './tool_summary.js'
	import type { ChatDetailLoader, ChatToolCall } from './types.js'

	// 折叠态预览 7 行；展开后可视区高 11 行（20px/行 + pt-2 8px = max-h-57），更长在区内滚动。
	const PREVIEW_LINES = 7

	let {
		tool,
		onloaddetail,
	}: {
		tool: ChatToolCall
		/** 展开被截断的内容时按条目 seq 向后端取全文；不传或失败时保持预览。 */
		onloaddetail?: ChatDetailLoader
	} = $props()

	interface SectionState {
		open: boolean
		failed: boolean
		full: string | null
	}

	let inputView = $state<SectionState>({ open: false, failed: false, full: null })
	let outputView = $state<SectionState>({ open: false, failed: false, full: null })

	const inputText = $derived(toolInputText(tool) ?? '')
	const outputText = $derived(tool.output ?? '')
	// 全文总行数：历史预览带后端给的总行数，实时流里 input/output 就是全文。
	const inputTotal = $derived(tool.inputLines ?? splitLines(inputText).length)
	const outputTotal = $derived(tool.outputLines ?? splitLines(outputText).length)
	// 手上的文本比总行数短 → 只有预览；展开需要问后端要。
	const inputTruncated = $derived(splitLines(inputText).length < inputTotal)
	const outputTruncated = $derived(splitLines(outputText).length < outputTotal)

	const inputRemaining = $derived(Math.max(0, inputTotal - PREVIEW_LINES))
	const outputRemaining = $derived(Math.max(0, outputTotal - PREVIEW_LINES))
	const inputShown = $derived(
		inputView.open ? (inputView.full ?? inputText) : previewLines(inputText, PREVIEW_LINES),
	)
	const outputShown = $derived(
		outputView.open ? (outputView.full ?? outputText) : previewLines(outputText, PREVIEW_LINES),
	)

	/** 折叠行的动作：收起；或展开（只有预览时先按 seq 向后端取全文）。 */
	async function toggle(key: 'input' | 'output'): Promise<void> {
		const view = key === 'input' ? inputView : outputView
		if (view.open) {
			view.open = false
			return
		}
		const truncated = key === 'input' ? inputTruncated : outputTruncated
		const seq = tool.seq
		if (!truncated || view.full != null || !onloaddetail || seq == null) {
			view.open = true
			return
		}
		view.failed = false
		try {
			const detail = await onloaddetail(seq)
			if (detail?.toolInput != null) inputView.full = detail.toolInput
			if (detail?.toolOutput != null) outputView.full = detail.toolOutput
			if (detail == null) {
				view.failed = true
				return
			}
			view.open = true
		} catch {
			view.failed = true
		}
	}
</script>

{#snippet foldbar(kind: 'input' | 'output', view: SectionState, remaining: number)}
	<div class="flex min-h-10 items-center gap-1 pr-2 pt-1 pb-2 pl-2.5 text-xs text-foreground/70">
		{#if !view.open}
			<span>{view.failed ? t('kit.chat.detail_failed') : formatKey('kit.chat.tool.more_lines', { n: remaining })}</span>
		{/if}
		<ActionIcon
			class="px-1.5 text-xs font-normal text-foreground/80"
			size="xs"
			action={() => toggle(kind)}
			ariaLabel={view.open ? t('kit.chat.tool.collapse') : t('kit.chat.tool.expand')}
		>
			{#snippet idle()}
				{view.open ? t('kit.chat.tool.collapse') : t('kit.chat.tool.expand')}
			{/snippet}
			{#snippet loading()}
				<Spinner size={12} class="animate-spin" />
			{/snippet}
		</ActionIcon>
	</div>
{/snippet}

{#if inputText || outputText}
	<div class="pt-2">
		<div class="flex w-full min-w-0 flex-col overflow-hidden rounded-md bg-muted/60">
			{#if inputText}
				<pre
					class={cn(
						'max-h-57 w-full px-2.5 pt-2 font-mono text-xs leading-5 [overflow-wrap:anywhere] whitespace-pre-wrap text-foreground [scrollbar-width:none] [&::-webkit-scrollbar]:hidden',
						/* 折叠时只截断不滚动（长行折行数超了也不出滚动条）；展开后才可滚。 */
						inputView.open ? 'overflow-auto' : 'overflow-hidden',
						inputRemaining === 0 && 'pb-2',
					)}>{inputShown}</pre>
				{#if inputRemaining > 0}
					{@render foldbar('input', inputView, inputRemaining)}
				{/if}
			{/if}
			{#if outputText}
				<pre
					class={cn(
						'max-h-57 w-full px-2.5 pt-2 font-mono text-xs leading-5 [overflow-wrap:anywhere] whitespace-pre-wrap text-foreground/70 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden',
						outputView.open ? 'overflow-auto' : 'overflow-hidden',
						inputText && 'border-t border-border',
						outputRemaining === 0 && 'pb-2',
					)}>{outputShown}</pre>
				{#if outputRemaining > 0}
					{@render foldbar('output', outputView, outputRemaining)}
				{/if}
			{/if}
		</div>
	</div>
{/if}
