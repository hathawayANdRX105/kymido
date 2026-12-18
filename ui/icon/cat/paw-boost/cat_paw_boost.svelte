<script lang="ts">
	// 喷气从掌根下方延伸；云团逐个散开，长尾气不受图标画布裁切。
	import { Spring, prefersReducedMotion } from 'svelte/motion'

	let { size = 56, launching = false, fade = 0 }: { size?: number; launching?: boolean; fade?: number } = $props()
	const flight = new Spring(0, { stiffness: 0.12, damping: 0.74 })

	$effect(() => {
		void flight.set(launching ? 1 : 0, prefersReducedMotion.current ? { instant: true } : undefined)
	})

	const rise = $derived(flight.current * -15)
	const tilt = $derived((1 - flight.current) * -5)
	const exhaust = $derived(flight.current)
	const clouds = [
		{ id: 'left', x: 134, y: 285, scale: 0.85, drift: -24, delay: 0 },
		{ id: 'right', x: 211, y: 305, scale: 0.95, drift: 22, delay: 0.1 },
		{ id: 'middle', x: 168, y: 333, scale: 1.2, drift: -6, delay: 0.2 },
		{ id: 'far-left', x: 117, y: 345, scale: 0.6, drift: -28, delay: 0.3 },
		{ id: 'far-right', x: 226, y: 355, scale: 0.7, drift: 25, delay: 0.35 },
	] as const
</script>

<svg
	class="paw-boost size-full"
	width={size}
	height={size}
	viewBox="60 0 240 280"
	fill="none"
	aria-hidden="true"
	focusable="false"
	data-paw-boost
	style:opacity={1 - fade}
>
	<g transform={`translate(0 ${rise}) rotate(${tilt} 180 145)`}>
		<g transform="translate(-54 -103.5) scale(1.3)">
			<path class="paw-shape" d="M139 239q-8-10-18-21-16-13-13-27 3-12 15-12 10 0 18 12-7-21 5-29 13-9 23 13-3-23 11-28 15-4 19 22 6-20 20-16 14 4 8 25 15-7 23 4 10 13-2 29-12 18-27 26l-11 11Z" />
			<ellipse class="toe-bean" cx="129" cy="193" rx="8" ry="10" transform="rotate(-25 129 193)" />
			<ellipse class="toe-bean" cx="159" cy="177" rx="8" ry="10" transform="rotate(-8 159 177)" />
			<ellipse class="toe-bean" cx="189" cy="177" rx="8" ry="10" transform="rotate(10 189 177)" />
			<ellipse class="toe-bean" cx="216" cy="190" rx="8" ry="10" transform="rotate(22 216 190)" />
			<path class="main-bean" d="M151 211q-9-7-2-15 7-5 13-1 8-15 20-9 8 4 8 12 12-1 13 9 1 11-12 13l-15-3q-17 8-25-6Z" />
		</g>
	</g>
	<g class="exhaust" opacity={exhaust} data-paw-exhaust transform={`translate(0 ${rise})`}>
		<g transform={`translate(180 222) scale(1 ${exhaust}) translate(-180 -222)`}>
			<path class="jet-line" d="M146 225q-10 29-7 55m38-54v81m26-83q12 26 7 61" />
			<path class="jet-line jet-detail" d="M157 239v32m35-25v43m-66-47-5 22m104-18 5 24" />
		</g>
		{#each clouds as cloud (cloud.id)}
			{@const spread = Math.max(0, Math.min(1, (exhaust - cloud.delay) / (1 - cloud.delay)))}
			<g data-exhaust-cloud opacity={spread} transform={`translate(${cloud.x + cloud.drift * spread} ${cloud.y + spread * 12}) scale(${cloud.scale * (0.5 + spread * 0.5)})`}>
				<path class="puff" d="M-20 7c-12 1-16-13-6-18-2-12 14-17 20-7 9-13 26-5 23 6 14-1 19 15 6 20-6 10-19 10-25 3-6 6-15 5-18-4Z" />
			</g>
		{/each}
	</g>
</svg>

<style>
	.paw-boost { display: block; overflow: visible; }
	.paw-shape { fill: var(--background); stroke: var(--foreground); stroke-width: 5; stroke-linejoin: round; }
	.toe-bean, .main-bean { fill: var(--foreground); stroke: none; }
	.exhaust { stroke: var(--foreground); stroke-width: 4; stroke-linecap: round; stroke-linejoin: round; }
	.jet-detail { stroke-width: 2.5; }
	.puff { fill: var(--background); stroke-width: 3.5; }
</style>
