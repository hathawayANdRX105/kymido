<script lang="ts">
	// Writing 活动指示：几条横线依次从左到右扫光，线条本身不位移。
	// 最后一条扫完后循环回到第一条（每行相同动画、按顺序错开延迟）。
	let {
		size = 16,
		active = true,
		class: className,
		label,
	}: { size?: number; active?: boolean; class?: string; label?: string } = $props()

	const LINES = [92, 74, 96, 58]
</script>

<span
	class="writing-lines shrink-0 {className ?? ''}"
	style:width="{size}px"
	style:height="{size}px"
	data-active={active}
	role={label ? 'img' : undefined}
	aria-label={label}
	aria-hidden={label ? undefined : 'true'}
>
	{#each LINES as width, index (index)}
		<span class="writing-line" style="--i: {index}; width: {width}%"></span>
	{/each}
</span>

<style>
	.writing-lines {
		display: inline-flex;
		flex-direction: column;
		justify-content: center;
		gap: 2px;
		color: currentColor;
	}
	.writing-line {
		display: block;
		height: 2px;
		border-radius: 999px;
		background-image:
			linear-gradient(90deg, transparent 0%, currentColor 50%, transparent 100%),
			linear-gradient(currentColor, currentColor);
		background-size:
			65% 100%,
			100% 100%;
		background-repeat: no-repeat;
		background-position:
			-80% 0,
			0 0;
		opacity: 0.28;
	}
	.writing-lines[data-active='true'] .writing-line {
		animation: writing-sweep 2.4s linear infinite;
		animation-delay: calc(var(--i) * 0.32s);
	}
	@keyframes writing-sweep {
		0% {
			background-position:
				-80% 0,
				0 0;
			opacity: 0.28;
		}
		12% {
			opacity: 1;
		}
		30% {
			background-position:
				140% 0,
				0 0;
			opacity: 0.9;
		}
		40% {
			opacity: 0.28;
		}
		100% {
			background-position:
				140% 0,
				0 0;
			opacity: 0.28;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.writing-lines .writing-line {
			animation: none !important;
			opacity: 0.55;
			background-position:
				40% 0,
				0 0;
		}
	}
</style>
