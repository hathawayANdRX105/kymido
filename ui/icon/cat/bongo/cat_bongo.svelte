<script lang="ts">
	// 两只小手交替弹起拍键，轨迹跟随同一抛物线进度，离屏时复位。
	import { Spring, Tween, prefersReducedMotion } from 'svelte/motion'
	import { linear } from 'svelte/easing'

	let { size = 194 }: { size?: number } = $props()
	const leftPaw = new Tween(0)
	const rightPaw = new Tween(0)
	const tapBounce = new Spring(0, { stiffness: 0.4, damping: 0.55 })
	const beat = new Tween(0)
	const hands = [
		{ id: 'left', x: 143, side: -1, motion: leftPaw },
		{ id: 'right', x: 202, side: 1, motion: rightPaw },
	] as const
	let onScreen = $state(false)
	let pageVisible = $state(true)
	const active = $derived(onScreen && pageVisible && !prefersReducedMotion.current)

	function observe(node: SVGSVGElement) {
		pageVisible = !document.hidden
		const observer = new IntersectionObserver(([entry]) => (onScreen = entry.isIntersecting))
		observer.observe(node)
		return () => observer.disconnect()
	}

	$effect(() => {
		function reset() {
			void beat.set(0, { duration: 0 })
			void leftPaw.set(0, { duration: 0 })
			void rightPaw.set(0, { duration: 0 })
			void tapBounce.set(0, { instant: true })
		}
		if (!active) {
			reset()
			return
		}
		let cancelled = false
		async function tap(paw: Tween<number>) {
			void paw.set(0, { duration: 0 })
			void paw.set(1, { duration: 480, easing: linear })
			void tapBounce.set(1)
			void beat.set(0, { duration: 0 })
			await beat.set(1, { duration: 120 })
			if (cancelled) return
			void tapBounce.set(0)
			await beat.set(2, { duration: 160 })
		}
		void (async () => {
			while (!cancelled) {
				await tap(leftPaw)
				if (cancelled) return
				await tap(rightPaw)
				if (cancelled) return
			}
		})()
		return () => {
			cancelled = true
			reset()
		}
	})
</script>

<svelte:document onvisibilitychange={() => (pageVisible = !document.hidden)} />

<svg
	class="bongo-cat"
	width={size}
	height={size}
	viewBox="0 0 360 280"
	fill="none"
	aria-hidden="true"
	focusable="false"
	data-cat-bongo
	data-typing={active}
	{@attach observe}
>
	<path class="keyboard" d="m45 209 211-2 47 24-208 3Z" />
	<path class="key-line" d="m73 214 180-2m-164 9 179-2m-158 9 162-2m-166-11 12 16m11-16 12 16m11-16 12 16m11-16 12 16m11-16 12 15m11-15 12 15m11-15 12 15m11-15 11 15" />
	<path class="head" d="M96 190q-9-31 11-55l-1-33q0-11 11-5l29 21q31-15 58-1l27-20q11-7 11 6l-2 33q21 23 15 56Z" />
	<path class="fur-line" d="m117 109 14 13m103-12-14 13" />
	<circle class="eye" cx="157" cy="159" r="4" />
	<circle class="eye" cx="199" cy="159" r="4" />
	<path class="nose" d="m174 174 11-1-5 7Z" />
	<path class="mouth" d="M180 181q-6 6-13 0m13 0q7 6 14-1" />
	{#each hands as hand (hand.id)}
		{@const progress = hand.motion.current}
		{@const arc = 4 * progress * (1 - progress)}
		<g data-bongo-paw={hand.id} data-paw-lift={arc * 55} transform={`translate(${hand.x + hand.side * arc * 11} ${204 - arc * 55}) rotate(${hand.side * arc * 15})`}>
			<path class="paw-trail" opacity={arc * 0.65} d="M-7 15v6m14-9v6" />
			<path class="paw" d="M-10-10c-6 3-7 12-2 17 5 5 15 6 21 1 6-5 7-13 1-17-5-4-14-4-20-1Z" />
			<path class="finger" d="m2 2 1 5" />
		</g>
	{/each}
	<path class="tap-marks" opacity={Math.min(1, tapBounce.current)} d="m128 221-5 4m26-3 4 4m39-5-4 4m26-3 5 4" />
	<path class="tick" d="m81 143-10-5m13 23-13 1m210-22 10-6m-7 23 12 2" />
</svg>

<style>
	.bongo-cat { display: block; overflow: visible; }
	.keyboard { fill: var(--background); stroke: var(--foreground); stroke-width: 3; stroke-linejoin: round; }
	.key-line { stroke: var(--foreground); stroke-width: 1.6; stroke-linecap: round; stroke-linejoin: round; }
	.head, .paw { fill: var(--background); stroke: var(--foreground); stroke-width: 5; stroke-linecap: round; stroke-linejoin: round; }
	.paw { stroke-width: 4; }
	.fur-line, .mouth, .finger, .tick { fill: none; stroke: var(--foreground); stroke-width: 2.8; stroke-linecap: round; stroke-linejoin: round; }
	.finger { stroke-width: 2; }
	.eye, .nose { fill: var(--foreground); stroke: none; }
	.paw-trail, .tap-marks { stroke: var(--foreground); stroke-width: 2; stroke-linecap: round; }
</style>
