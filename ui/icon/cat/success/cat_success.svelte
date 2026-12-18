<script lang="ts">
	// 两套成功提示沿用主页挑选稿 12A 和 12C，不添加额外提示文案。
	import { onDestroy } from 'svelte'
	import { Tween, prefersReducedMotion } from 'svelte/motion'
	import { cubicOut } from 'svelte/easing'

	let {
		show,
		variant = 'cheer',
		size = 76,
		word = '',
	}: { show: boolean; variant?: 'cheer' | 'peek'; size?: number; word?: string } = $props()

	const pop = new Tween(0, { duration: 420, easing: cubicOut })
	const tick = new Tween(0, { duration: 300, easing: cubicOut })
	const leftPaw = new Tween(0, { duration: 380, easing: cubicOut })
	const rightPaw = new Tween(0, { duration: 380, easing: cubicOut })
	const wave = new Tween(0, { duration: 640, easing: cubicOut })
	let timer: ReturnType<typeof setTimeout> | undefined
	let sequence = 0

	$effect(() => {
		clearTimeout(timer)
		if (!show) {
			sequence++
			void pop.set(0, { duration: 180 })
			void tick.set(0, { duration: 0 })
			void leftPaw.set(0, { duration: 0 })
			void rightPaw.set(0, { duration: 0 })
			void wave.set(0, { duration: 0 })
			return
		}
		const current = ++sequence
		if (prefersReducedMotion.current) {
			void pop.set(1, { duration: 0 })
			void tick.set(1, { duration: 0 })
			void leftPaw.set(1, { duration: 0 })
			void rightPaw.set(1, { duration: 0 })
			void wave.set(1, { duration: 0 })
			return
		}
		void pop.set(1)
		void (async () => {
			if (variant === 'cheer') {
				await Promise.all([leftPaw.set(1), rightPaw.set(1)])
			} else {
				await wave.set(1)
			}
			if (current === sequence) await tick.set(1)
		})()
		timer = setTimeout(() => {
			if (current === sequence) void pop.set(0, { duration: 180 })
		}, 2300)
	})

	const bob = $derived((1 - pop.current) * 8)
	const leftTransform = $derived(`translate(${-4 * leftPaw.current}px, ${-13 * leftPaw.current}px) rotate(${-14 * leftPaw.current}deg)`)
	const rightTransform = $derived(`translate(${4 * rightPaw.current}px, ${-13 * rightPaw.current}px) rotate(${14 * rightPaw.current}deg)`)
	const waveTransform = $derived(`rotate(${-16 * wave.current}deg) translate(${-2 * wave.current}px, ${-3 * wave.current}px)`)
	onDestroy(() => {
		sequence++
		clearTimeout(timer)
		void pop.set(0, { duration: 0 })
		void tick.set(0, { duration: 0 })
		void leftPaw.set(0, { duration: 0 })
		void rightPaw.set(0, { duration: 0 })
		void wave.set(0, { duration: 0 })
	})
</script>

<svg
	class:peek={variant === 'peek'}
	class="success-cat"
	width={size}
	height={size}
	viewBox="0 0 100 76"
	fill="none"
	aria-hidden="true"
	focusable="false"
	data-cat-success={variant}
	style:opacity={pop.current}
	style:transform={`translateY(${bob}px) scale(${0.72 + pop.current * 0.28})`}
>
	<g class="cat-body">
		<path class="cat-shape" d="M18 59q-5-15 5-27l-1-17q0-6 6-3l12 9q12-5 24 0l12-9q6-3 6 3l-1 17q10 13 5 27Z" />
		<path class="cat-crease" d="m27 21 6 6m34-6-6 6" />
		<path class="cat-eye" d="M36 39q4-6 8 0m13 0q4-6 8 0" />
		<path class="cat-nose" d="m47 46 7-.5-3.5 4Z" />
		<path class="cat-crease" d="M51 50q-3 4-7 0m7 0q4 4 8-.5" />
		{#if variant === 'cheer'}
			<g class="paw left-paw" style:transform={leftTransform}><path class="cat-shape" d="M19 47q-9-4-8-13-5-5-1-9 4-4 8 1 7-3 10 3 5 4 2 10-2 6-11 8Z" /></g>
			<g class="paw right-paw" style:transform={rightTransform}><path class="cat-shape" d="M69 47q9-4 8-13 5-5 1-9-4-4-8 1-7-3-10 3-5 4-2 10 2 6 11 8Z" /></g>
		{:else}
			<g class="peek-paw" style:transform={waveTransform}><path class="cat-shape" d="M70 52q-7-8-2-15 4-5 9-1 8-2 10 6 1 7-6 11" /></g>
			<g class="big-tick" style:stroke-dasharray="45" style:stroke-dashoffset={tick.current ? 0 : 45}>
				<path d="m72 28 8 7 16-20" />
			</g>
		{/if}
	</g>
	<g class="fx-word" opacity={tick.current}>
		{#if variant === 'peek'}
			<path d="M13 15v-7m-3.5 3.5h7m68 30v-7m-3.5 3.5h7" />
		{:else}
			<path d="m82 14 2 5 5 1.5-5 2-2 5-2-5-5-2 5-1.5Z" />
		{/if}
	</g>
	<text class="success-word" x="52" y="14" text-anchor="middle" textLength="34" lengthAdjust="spacingAndGlyphs">
		{word}
	</text>
</svg>

<style>
	.success-cat { position: absolute; z-index: 2; top: 0; right: 0; display: block; overflow: visible; pointer-events: none; transform-origin: 50% 100%; }
	.cat-shape { fill: var(--background); stroke: var(--foreground); stroke-width: 2.8; stroke-linecap: round; stroke-linejoin: round; }
	.cat-crease { fill: none; stroke: var(--foreground); stroke-width: 1.6; stroke-linecap: round; stroke-linejoin: round; }
	.cat-eye, .cat-nose, .big-tick { fill: var(--foreground); stroke: var(--foreground); stroke-width: 2.4; stroke-linecap: round; stroke-linejoin: round; }
	.big-tick { fill: none; transition: stroke-dashoffset 180ms ease-out; }
	.fx-word { fill: none; stroke: var(--foreground); stroke-width: 2.2; stroke-linecap: round; stroke-linejoin: round; }
	.success-word { fill: var(--foreground); stroke: var(--background); stroke-width: 2.2; paint-order: stroke; stroke-linejoin: round; font-family: var(--font-sans); font-size: 10px; font-weight: 800; }
	.left-paw { transform-origin: 20px 47px; }
	.right-paw { transform-origin: 76px 47px; }
	.peek-paw { transform-origin: 75px 52px; }
	.peek-paw path { fill: var(--background); }
	@media (prefers-reduced-motion: reduce) { .big-tick{transition:none} }
</style>
