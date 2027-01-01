<script lang="ts">
	// Searching 活动指示：单点组成的圆边 + 旋转扫描光线。active=false 时停在静止帧。
	let {
		size = 16,
		active = true,
		class: className,
		label,
	}: { size?: number; active?: boolean; class?: string; label?: string } = $props()

	const DOTS = Array.from({ length: 12 }, (_, index) => {
		const angle = (index / 12) * Math.PI * 2 - Math.PI / 2
		return {
			cx: 12 + Math.cos(angle) * 8.8,
			cy: 12 + Math.sin(angle) * 8.8,
			opacity: index % 3 === 0 ? 0.95 : 0.55,
		}
	})
</script>

<svg
	viewBox="0 0 24 24"
	width={size}
	height={size}
	class="searching-radar shrink-0 {className ?? ''}"
	data-active={active}
	role={label ? 'img' : undefined}
	aria-label={label}
	aria-hidden={label ? undefined : 'true'}
	fill="none"
	stroke="currentColor"
>
	{#each DOTS as dot, index (index)}
		<circle cx={dot.cx} cy={dot.cy} r="0.85" fill="currentColor" stroke="none" opacity={dot.opacity} />
	{/each}
	<g class="beam" data-active={active}>
		<path d="M12 12 L12 3.2 A8.8 8.8 0 0 1 18.2 5.8 Z" fill="currentColor" stroke="none" opacity="0.28" />
		<path d="M12 12 L12 3.2" stroke-width="1.5" stroke-linecap="round" />
	</g>
	<circle cx="12" cy="12" r="1.1" fill="currentColor" stroke="none" opacity="0.85" />
</svg>

<style>
	.beam {
		transform-origin: 12px 12px;
		transform-box: view-box;
	}
	.searching-radar[data-active='true'] .beam {
		animation: radar-spin 2.4s linear infinite;
	}
	@keyframes radar-spin {
		from {
			transform: rotate(0deg);
		}
		to {
			transform: rotate(360deg);
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.searching-radar .beam {
			animation: none !important;
			transform: rotate(40deg);
		}
	}
</style>
