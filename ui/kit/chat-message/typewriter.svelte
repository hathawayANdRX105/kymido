<script lang="ts">
	// 打字机：把不断增长的目标文本逐字放出，交给 children 渲染（Markdown 保持完整解析）。
	// 光标与淡入遮罩是渲染后的 DOM 覆盖层，不进入 Markdown 源文本。
	import type { Snippet } from 'svelte'
	import { typewriterTick, type TypewriterOptions } from './typewriter.js'

	let {
		text,
		animate = true,
		from = 0,
		options = {},
		onReveal,
		children,
	}: {
		text: string
		/** 初次挂载时是否已经在流式中；已结束的消息直接全文显示。 */
		animate?: boolean
		/** 从第几个字符开始显示；final 接续已流式显示的正文。 */
		from?: number
		options?: TypewriterOptions
		onReveal?: (done: boolean) => void
		children: Snippet<[string]>
	} = $props()

	const reduceMotion =
		typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches
	// svelte-ignore state_referenced_locally
	let everLive = animate && !reduceMotion
	// svelte-ignore state_referenced_locally
	let current = everLive ? Math.min(from, text.length) : text.length
	let revealed = $state(current)
	let frame = 0
	let last = 0
	let lastCommit = 0
	let root: HTMLElement | null = $state(null)
	let host: HTMLElement | null = $state(null)
	let mask = $state('')
	let cursor = $state<{ x: number; y: number; height: number } | null>(null)
	// 私有区字符：只用于在渲染结果里定位光标插入点，随后被移除。
	const CURSOR = '\uE000'

	let announced: boolean | null = null
	function announce(done: boolean): void {
		if (announced === done) return
		announced = done
		onReveal?.(done)
	}

	$effect(() => {
		const target = text.length
		if (animate) everLive = true
		if (!everLive) {
			current = target
			revealed = target
			announce(true)
			return
		}
		if (target <= current) {
			announce(true)
			return
		}
		if (frame !== 0) return
		announce(false)
		last = performance.now()
		const step = (now: number) => {
			const elapsed = Math.max(1, Math.min(64, now - last))
			last = now
			const tick = typewriterTick(current, text.length, elapsed, options)
			current = tick.revealed
			// Markdown 重解析代价随正文增长：短文本逐帧提交，长文本降频。
			const commitMs = text.length > 4000 ? 32 : 16
			if (tick.done || now - lastCommit >= commitMs) {
				lastCommit = now
				revealed = current
			}
			if (tick.done) announce(true)
			frame = tick.done ? 0 : requestAnimationFrame(step)
		}
		frame = requestAnimationFrame(step)
		return () => {
			if (frame !== 0) cancelAnimationFrame(frame)
			frame = 0
		}
	})

	// children 每次重渲染都会带回哨兵：量出它在容器里的位置，换成遮罩淡入 + 竖线光标。
	$effect(() => {
		void revealed
		void text.length
		if (!root || !host) return
		const walker = document.createTreeWalker(host, NodeFilter.SHOW_TEXT)
		let edge: Text | null = null
		while (walker.nextNode()) {
			const node = walker.currentNode as Text
			if (node.data.includes(CURSOR)) {
				edge = node
				break
			}
		}
		if (!edge) {
			cursor = null
			mask = ''
			return
		}
		const index = edge.data.indexOf(CURSOR)
		const range = document.createRange()
		range.setStart(edge, index)
		range.setEnd(edge, index + CURSOR.length)
		const rect = range.getBoundingClientRect()
		const base = root.getBoundingClientRect()
		const x = rect.left - base.left
		const y = rect.top - base.top
		const height = rect.height || 16
		cursor = { x, y, height }
		// 光标附近逐渐不透明：新字符从透明边缘滑出，离开后完全清晰。
		mask = `radial-gradient(circle 16px at ${x}px ${y + height / 2}px, transparent 0%, black 100%)`
		const tail = edge.splitText(index)
		tail.deleteData(0, CURSOR.length)
	})
</script>

<div class="relative" bind:this={root}>
	<div bind:this={host} style={mask ? `mask-image: ${mask}; -webkit-mask-image: ${mask};` : ''}>
		{@render children(text.slice(0, revealed) + (revealed < text.length ? CURSOR : ''))}
	</div>
	{#if cursor}
		<span
			class="type-cursor animate-caret-blink"
			aria-hidden="true"
			style:left={`${cursor.x}px`}
			style:top={`${cursor.y}px`}
			style:height={`${cursor.height}px`}
		></span>
	{/if}
</div>

<style>
	.type-cursor {
		position: absolute;
		width: 2px;
		border-radius: 1px;
		background: var(--foreground);
	}
</style>
