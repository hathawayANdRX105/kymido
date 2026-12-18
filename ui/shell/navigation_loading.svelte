<script lang="ts">
	// 路由切换时的加载层：胶囊复用 kit 的点阵加载组件，curtain 仍由本层负责。
	import { LoadingCapsule } from '$kit/dot-matrix/index.js'

	let {
		mode,
		phase,
		label,
	}: { mode: 'capsule' | 'curtain'; phase: 'loading' | 'reveal'; label: string } = $props()
</script>

{#if mode === 'capsule'}
	<div class="nav-capsule-layer" data-phase={phase}>
		<div class="nav-capsule-slot">
			<LoadingCapsule {label} {phase} />
		</div>
	</div>
{:else}
	<div class="nav-curtain" data-phase={phase} role="status" aria-live="polite" aria-label={label}></div>
{/if}

<style>
	.nav-capsule-layer,
	.nav-curtain {
		position: absolute;
		inset: 0;
		pointer-events: none;
	}
	.nav-capsule-layer {
		z-index: 120;
	}
	.nav-capsule-slot {
		position: absolute;
		left: 50%;
		top: calc(env(safe-area-inset-top) + 3.5rem);
		transform: translateX(-50%);
	}
	.nav-curtain {
		z-index: 100;
		background: var(--loading-curtain);
	}
</style>
