<script lang="ts">
	// 工具调用的展开内容：输入在上、输出在下，装在同一个面板里。
	// 输入按参数条目分行（过长折行），文字比输出亮一档（text-foreground vs text-foreground/70）。
	// 折叠态只显示前几行（输入 7 行 / 输出 10 行）；历史消息只带预览，
	// 点「还有 N 行」后的三角按钮（ActionIcon）时才向后端取全文，加载中该按钮转圈。
	import { cn } from '$helper/utils.js'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { ActionIcon } from '$kit/action-icon/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { Spinner } from '$ui/icon/animated/spinner/index.js'
	import { previewLines, splitLines, toolInputText } from './tool_summary.js'
	import type { ChatToolCall, ChatToolDetailLoader } from './types.js'

	const INPUT_PREVIEW_LINES = 7
	const OUTPUT_PREVIEW_LINES = 10

	let {
		tool,
		onloaddetail,
	}: {
		tool: ChatToolCall
		/** 展开被截断的内容时向后端取全文；不传或失败时保持预览。 */
		onloaddetail?: ChatToolDetailLoader
	} = $props()

	interface SectionState {
		open: boolean
		full: string | null
	}

	let inputView = $state<SectionState>({ open: false, full: null })
	let outputView = $state<SectionState>({ open: false, full: null })

	const inputText = $derived(toolInputText(tool) ?? '')
	const outputText = $derived(tool.output ?? '')
	// 全文总行数：历史预览带后端给的总行数，实时流里 input/output 就是全文。
	const inputTotal = $derived(tool.inputLines ?? splitLines(inputText).length)
	const outputTotal = $derived(tool.outputLines ?? splitLines(outputText).length)
	// 手上的文本比总行数短 → 只有预览；展开需要问后端要。
	const inputTruncated = $derived(splitLines(inputText).length < inputTotal)
	const outputTruncated = $derived(splitLines(outputText).length < outputTotal)

	const inputRemaining = $derived(Math.max(0, inputTotal - INPUT_PREVIEW_LINES))
	const outputRemaining = $derived(Math.max(0, outputTotal - OUTPUT_PREVIEW_LINES))
	const inputShown = $derived(
		inputView.open ? (inputView.full ?? inputText) : previewLines(inputText, INPUT_PREVIEW_LINES),
	)
	const outputShown = $derived(
		outputView.open ? (outputView.full ?? outputText) : previewLines(outputText, OUTPUT_PREVIEW_LINES),
	)

	/** 三角按钮的动作：收起；或展开（只有预览时先向后端取全文）。 */
	async function toggle(key: 'input' | 'output'): Promise<void> {
		const view = key === 'input' ? inputView : outputView
		if (view.open) {
			view.open = false
			return
		}
		const truncated = key === 'input' ? inputTruncated : outputTruncated
		if (!truncated || view.full != null || !onloaddetail) {
			view.open = true
			return
		}
		const detail = await onloaddetail(tool.id)
		if (detail?.toolInput != null) inputView.full = detail.toolInput
		if (detail?.toolOutput != null) outputView.full = detail.toolOutput
		view.open = true
	}
</script>

{#snippet foldbar(kind: 'input' | 'output', view: SectionState, remaining: number)}
	<div class="flex min-h-10 items-center gap-1.5 px-2.5 pt-1 pb-2 text-xs text-foreground/70">
		{#if !view.open}
			<span>{formatKey('kit.chat.tool.more_lines', { n: remaining })}</span>
		{/if}
		<ActionIcon
			class="rounded-md p-0"
			size="icon-sm"
			action={() => toggle(kind)}
			ariaLabel={view.open ? t('kit.chat.tool.collapse') : t('kit.chat.tool.expand')}
		>
			{#snippet idle()}
				<Icon name={view.open ? 'caret-down' : 'caret-right'} size={14} />
			{/snippet}
			{#snippet loading()}
				<Spinner size={14} class="animate-spin" />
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
						'max-h-56 w-full overflow-auto px-2.5 pt-2 font-mono text-xs leading-5 [overflow-wrap:anywhere] whitespace-pre-wrap text-foreground',
						inputRemaining === 0 && 'pb-2',
					)}>{inputShown}</pre>
				{#if inputRemaining > 0}
					{@render foldbar('input', inputView, inputRemaining)}
				{/if}
			{/if}
			{#if outputText}
				<pre
					class={cn(
						'max-h-56 w-full overflow-auto px-2.5 pt-2 font-mono text-xs leading-5 [overflow-wrap:anywhere] whitespace-pre-wrap text-foreground/70',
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
