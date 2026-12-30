<script lang="ts">
	// Coding 活动指示：中间竖线从下到上先变暗再变亮；左右尖括号向两边分开、
	// 再向中间靠拢（像一对同步箭头），靠近后继续向两边分开，循环。
	let {
		size = 16,
		active = true,
		class: className,
		label,
	}: { size?: number; active?: boolean; class?: string; label?: string } = $props()
</script>

<svg
	viewBox="0 0 24 24"
	width={size}
	height={size}
	class="coding-brackets shrink-0 {className ?? ''}"
	data-active={active}
	role={label ? 'img' : undefined}
	aria-label={label}
	aria-hidden={label ? undefined : 'true'}
	fill="none"
	stroke="currentColor"
	stroke-width="2"
	stroke-linecap="round"
	stroke-linejoin="round"
>
	<path class="bracket bracket-left" d="M9.5 6.5 L5 12 L9.5 17.5" />
	<path class="bracket bracket-right" d="M14.5 6.5 L19 12 L14.5 17.5" />
	<path class="center-base" d="M12 21 V3" opacity="0.28" />
	<path class="center-sweep" d="M12 21 V3" stroke-dasharray="6 18" stroke-dashoffset="24" opacity="0.2" />
</svg>

<style>
	.bracket-left {
		transform-origin: 9.5px 12px;
		transform-box: view-box;
	}
	.bracket-right {
		transform-origin: 14.5px 12px;
		transform-box: view-box;
	}
	.coding-brackets[data-active='true'] .bracket-left {
		animation: coding-left 1.7s cubic-bezier(0.45, 0, 0.55, 1) infinite;
	}
	.coding-brackets[data-active='true'] .bracket-right {
		animation: coding-right 1.7s cubic-bezier(0.45, 0, 0.55, 1) infinite;
	}
	.coding-brackets[data-active='true'] .center-sweep {
		animation: coding-line 1.7s linear infinite;
	}
	@keyframes coding-left {
		0% {
			transform: translateX(0);
		}
		30% {
			transform: translateX(-2.6px);
		}
		32% {
			transform: translateX(-2.4px);
		}
		70% {
			transform: translateX(2.2px);
		}
		100% {
			transform: translateX(0);
		}
	}
	@keyframes coding-right {
		0% {
			transform: translateX(0);
		}
		30% {
			transform: translateX(2.6px);
		}
		32% {
			transform: translateX(2.4px);
		}
		70% {
			transform: translateX(-2.2px);
		}
		100% {
			transform: translateX(0);
		}
	}
	@keyframes coding-line {
		0% {
			stroke-dashoffset: 24;
			opacity: 0.15;
		}
		25% {
			opacity: 0.95;
		}
		75% {
			opacity: 0.95;
		}
		100% {
			stroke-dashoffset: 0;
			opacity: 0.15;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.coding-brackets .bracket,
		.coding-brackets .center-sweep {
			animation: none !important;
		}
		.coding-brackets .center-sweep {
			stroke-dashoffset: 9;
			opacity: 0.75;
		}
	}
</style>
