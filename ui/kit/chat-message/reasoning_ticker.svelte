<script lang="ts">
	// 思考过程单行播报：按“换行或满一行”切到下一视觉行，行变化用模糊渐入渐出。
	// 结束后只显示估算 token 数；流本身不带 usage。
	import { t } from '$i18n/index.svelte.js'
	import { cubicOut } from 'svelte/easing'
	import { blur } from 'svelte/transition'
	import BlurLine from './blur_line.svelte'

	let {
		text,
		active,
		duration = 500,
		tokens: tokensProp,
	}: { text: string; active: boolean; duration?: number; tokens?: number } = $props()

	let measurer = $state<HTMLElement | null>(null)
	let line = $state('')
	let lineStart = $state(0)

	// 历史预览只带首行，全文 token 估算由后端给出；实时流从 text 算。
	const tokens = $derived(tokensProp ?? estimateTokens(text))

	/** 流式事件不带 usage；按 CJK 逐字、其余字符约 4:1 估算。 */
	function estimateTokens(value: string): number {
		let cjk = 0
		let other = 0
		for (const char of value.trim()) {
			const code = char.codePointAt(0) ?? 0
			if ((code >= 0x3400 && code <= 0x9fff) || (code >= 0xf900 && code <= 0xfaff)) cjk += 1
			else other += 1
		}
		return cjk + Math.ceil(other / 4)
	}

	// 维护提醒：`·` 左侧的 Thinking / Thought 是英文产品前缀，不要翻译成中文；
	// 右侧推理正文保留模型原文，语言切换只影响界面文案。
	// 用同宽隐藏块真实排版，Range 的每个 client rect 就是一行。
	// 二分找到最后一行的起始字符：换行与自动折行都会推进这个偏移。
	$effect(() => {
		const source = text
		if (!active || !measurer) return
		if (measurer.getBoundingClientRect().width < 40) return
		const node = measurer.firstChild
		if (!(node instanceof Text) || node.length === 0) {
			line = ''
			return
		}
		const range = document.createRange()
		range.selectNodeContents(node)
		const rects = [...range.getClientRects()].filter((rect) => rect.height > 0)
		if (rects.length === 0) {
			line = ''
			return
		}
		if (rects.length === 1) {
			lineStart = 0
			line = source.trim()
			return
		}
		const lastTop = rects.at(-1)!.top
		let lo = 0
		let hi = node.length
		while (lo < hi) {
			const mid = Math.floor((lo + hi) / 2)
			const probe = document.createRange()
			probe.setStart(node, mid)
			probe.setEnd(node, Math.min(mid + 1, node.length))
			const rect = probe.getClientRects()[0]
			if (rect && rect.top < lastTop - 1) lo = mid + 1
			else hi = mid
		}
		lineStart = lo
		line = source.slice(lo).trim()
	})
</script>

<!-- 中间态：摘要行只播当前视觉行；过期后保留最后一行并显示估算 token 数。
     完整思考原文始终在展开面板中，不因摘要更新而删除。 -->
<span class="flex min-w-0 flex-1 items-center gap-1.5">
	{#if active}
		<span class="shrink-0">{t('kit.chat.reasoning_active')}</span>
		<span class="shrink-0">·</span>
		<span
			class="relative block h-5 min-w-0 flex-1 overflow-hidden"
			data-reasoning-line
		>
			<span
				aria-hidden="true"
				class="invisible absolute top-0 left-0 w-full whitespace-pre-wrap [overflow-wrap:anywhere]"
				bind:this={measurer}
			>{text}</span>
			<span class="block h-full min-w-0">
				<BlurLine text={line || '…'} keyValue={lineStart} {duration} />
			</span>
		</span>
	{:else}
		<span class="shrink-0">{t('kit.chat.reasoning_done')}</span>
		<span class="shrink-0">·</span>
		<span class="grid shrink-0 tabular-nums">
			{#key tokens}
				<span
					class="col-start-1 row-start-1"
					transition:blur={{ duration: Math.min(duration, 300), easing: cubicOut }}>{tokens}</span
				>
			{/key}
		</span>
	{/if}
</span>
