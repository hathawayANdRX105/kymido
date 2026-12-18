<script lang="ts">
	// 下坠时收爪，碰到页面底端后压扁成猫饼再轻轻弹回。
	import { Spring, prefersReducedMotion } from 'svelte/motion'

	let { size = 48, falling = false, landing = false }: { size?: number; falling?: boolean; landing?: boolean } = $props()
	const drop = new Spring(0, { stiffness: 0.2, damping: 0.65 })
	const landingBounce = new Spring(0, { stiffness: 0.3, damping: 0.5 })

	$effect(() => {
		void drop.set(falling ? 1 : 0, prefersReducedMotion.current ? { instant: true } : undefined)
	})
	$effect(() => {
		void landingBounce.set(landing ? 1 : 0, prefersReducedMotion.current ? { instant: true } : undefined)
	})

	const impact = $derived(landingBounce.current)
	const lift = $derived((1 - drop.current) * -18)
	const squashX = $derived(1 + impact * 0.18)
	const squashY = $derived(1 - impact * 0.4)
	const wind = $derived(1 - Math.min(1, impact))
</script>

<svg
	class="falling-cat size-full"
	width={size}
	height={size}
	viewBox="60 0 240 280"
	fill="none"
	aria-hidden="true"
	focusable="false"
	data-cat-falling
>
	<path class="wind" opacity={wind} d="M122 51v18m57-33v21m57 0v19" />
	<g transform={`translate(0 ${lift}) translate(180 216) scale(${squashX} ${squashY}) translate(-180 -216)`}>
		<path class="body" d="M111 194q-10-45 30-65 42-20 78-1 43 21 42 56 27 7 20 23-7 17-31 5-20 20-61 17-43 6-66-16-20 14-31 0-9-14 19-19Z" />
		<path class="head" d="m139 137-2-25q-1-11 10-6l18 12q21-6 40 0l18-12q11-6 10 6l-2 25q11 22-10 35-34 17-66 0-22-13-16-35Z" />
		<path class="scratch" d="m154 144 9 7m0-7-9 7m41-7 9 7m0-7-9 7" />
		<ellipse class="eye" cx="181" cy="162" rx="4" ry="5" />
		<path class="belly" d="M157 204q23-13 47 0-3 14-24 14-21 0-23-14Z" />
		<path class="leg" d="m118 194-27 19q-8 7 0 12 7 3 18-5l20-12m99-11 29 16q9 7 1 12-8 4-18-3l-23-11m-48 7-13 22q-3 8 6 10 8 1 14-9l13-19m18-7 13 22q5 8 13 4 6-5 0-12l-16-20" />
	</g>
	<g class="dust" opacity={impact}>
		<path d="m96 234-13 2m24 8-8 9m181-17 14 1m-26 9 8 8" />
	</g>
</svg>

<style>
	.falling-cat { display: block; overflow: visible; }
	.body, .head { fill: var(--background); stroke: var(--foreground); stroke-width: 5; stroke-linecap: round; stroke-linejoin: round; }
	.scratch, .wind, .leg, .dust { fill: none; stroke: var(--foreground); stroke-width: 3; stroke-linecap: round; stroke-linejoin: round; }
	.eye, .belly { fill: var(--foreground); stroke: none; }
	.wind { stroke-width: 2.5; }
</style>
