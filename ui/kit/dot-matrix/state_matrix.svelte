<script module lang="ts">
	// 统一的状态点阵（参照 Agent states 参考图）：11×11 网格，逐帧写亮度。
	// 帧循环全模块共用一条 rAF：只有挂载中、处于 active 的点阵才会被驱动；
	// 相位量化成有限步（LED 观感），同一步内不重复写 DOM。
	type Ticker = (now: number) => void
	const tickers = new Set<Ticker>()
	let frame = 0

	function loop(now: number): void {
		for (const tick of tickers) tick(now)
		frame = tickers.size > 0 ? requestAnimationFrame(loop) : 0
	}

	function addTicker(tick: Ticker): void {
		tickers.add(tick)
		if (frame === 0) frame = requestAnimationFrame(loop)
	}

	function removeTicker(tick: Ticker): void {
		tickers.delete(tick)
	}
</script>

<script lang="ts">
	import { GRID, matrixLight, type MatrixEffect } from './state_lights.js'

	let {
		kind = 'thinking',
		size = 18,
		speed = 1,
		active = true,
		label = '',
	}: {
		kind?: MatrixEffect
		size?: number
		speed?: number
		/** false 时停在固定相位（静态帧），不占帧循环。 */
		active?: boolean
		label?: string
	} = $props()

	const dotSize = $derived(Math.max(1, (size / GRID) * 0.62))
	let root: HTMLDivElement | undefined = $state()
	let spans: HTMLSpanElement[] = []

	/** 把某个相位的亮度写进网格；相位量化到 150 步（≈60fps），同一步跳过。 */
	function paint(effectName: MatrixEffect, p: number): void {
		if (!root) return
		if (spans.length !== root.children.length) {
			spans = Array.from(root.children) as HTMLSpanElement[]
		}
		let k = 0
		for (let r = 0; r < GRID; r += 1) {
			for (let c = 0; c < GRID; c += 1) {
				const light = matrixLight(effectName, r, c, p)
				const el = spans[k]
				k += 1
				if (!el) continue
				el.style.opacity = light.toFixed(2)
				el.style.transform = `scale(${(0.6 + light * 0.45).toFixed(2)})`
			}
		}
	}

	$effect(() => {
		const target = kind
		const pace = speed
		const on = active
		if (!root) return
		let lastStep = -1
		const draw = (p: number): void => {
			const step = Math.floor(p * 150)
			if (step === lastStep) return
			lastStep = step
			paint(target, step / 48)
		}
		if (!on) {
			draw(0.3)
			return
		}
		const reduced =
			typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
		if (reduced) {
			draw(0.3)
			return
		}
		const tick: Ticker = (now) => {
			draw((((now / 2600) * pace) % 1 + 1) % 1)
		}
		addTicker(tick)
		return () => removeTicker(tick)
	})
</script>

<div
	bind:this={root}
	class="state-matrix"
	role="img"
	aria-label={label || kind}
	data-kind={kind}
	style:width="{size}px"
	style:height="{size}px"
	style:grid-template-columns="repeat({GRID}, 1fr)"
>
	{#each Array(GRID * GRID) as _, i (i)}
		<span class="state-dot" style:width="{dotSize}px" style:height="{dotSize}px"></span>
	{/each}
</div>

<style>
	.state-matrix {
		display: grid;
		place-items: center;
		flex-shrink: 0;
		/* 不吃父级的 muted 文本色（chain-of-thought 头是 text-muted-foreground）：
		   点阵自己用前景色，暗色白、浅色黑灰。 */
		color: var(--foreground);
	}
	.state-dot {
		display: block;
		border-radius: 999px;
		background: currentColor;
		opacity: 0;
		will-change: opacity, transform;
	}
</style>
