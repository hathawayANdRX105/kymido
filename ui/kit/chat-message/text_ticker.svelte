<script lang="ts">
	// 过程正文单行播报：流式中按“换行或满一行”跟到最后一视觉行；完成后停在第一行。
	import { cubicOut } from 'svelte/easing'
	import { blur } from 'svelte/transition'
	import BlurLine from './blur_line.svelte'

	let {
		text,
		active,
		duration = 500,
	}: { text: string; active: boolean; duration?: number } = $props()

	let measurer = $state<HTMLElement | null>(null)
	let line = $state('')
	let lineStart = $state(0)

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

	// 完成后停在第一行，作为这条过程正文的摘要。
	const firstLine = $derived((text.trim().split('\n', 1)[0] ?? '').trim())
</script>

<span class="flex min-w-0 flex-1 items-center">
	{#if active}
		<span class="relative block h-5 min-w-0 flex-1 overflow-hidden" data-text-line>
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
		<span class="min-w-0 flex-1 truncate">{firstLine || '…'}</span>
	{/if}
</span>
