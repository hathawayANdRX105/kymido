<script lang="ts">
	// 加载胶囊：点阵波动 + 文案。外观由本组件负责，定位交给调用方。
	import { onDestroy } from 'svelte'
	import { Tween } from 'svelte/motion'
	import { cubicOut, linear } from 'svelte/easing'
	import SquareMatrix from './square_matrix.svelte'

	let {
		label,
		phase = 'loading',
	}: {
		label: string
		phase?: 'loading' | 'reveal'
	} = $props()

	const reduceMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
	let reducedMotion = $state(reduceMotionQuery.matches)
	const wave = new Tween(0, { duration: 1500, easing: linear })
	const entrance = new Tween(0, { duration: 520, easing: cubicOut })
	const capsuleStyle = $derived(
		`opacity: ${entrance.current}; transform: translateY(${(1 - entrance.current) * 24}px) scale(${0.99 + entrance.current * 0.01})`,
	)

	function updateMotionPreference(): void {
		reducedMotion = reduceMotionQuery.matches
	}

	$effect(() => {
		const revealing = phase === 'reveal'
		const entranceDuration = reducedMotion ? 0 : revealing ? 400 : 350
		void entrance.set(revealing ? 0 : 1, { duration: entranceDuration })
	})
	$effect(() => {
		if (reducedMotion || phase !== 'loading') return
		let cancelled = false
		const animate = (): void => {
			void wave.set(1, { duration: 1500, easing: linear }).then(() => {
				if (cancelled) return
				void wave.set(0, { duration: 0 })
				animate()
			})
		}
		void wave.set(0, { duration: 0 })
		animate()
		return () => {
			cancelled = true
			void wave.set(0, { duration: 0 })
		}
	})

	reduceMotionQuery.addEventListener('change', updateMotionPreference)
	onDestroy(() => {
		reduceMotionQuery.removeEventListener('change', updateMotionPreference)
		void entrance.set(entrance.current, { duration: 0 })
	})
</script>

<div class="loading-capsule" role="status" aria-live="polite" aria-label={label} style={capsuleStyle}>
	<SquareMatrix progress={wave.current} static={reducedMotion} />
	<span class="loading-capsule-text">{label}</span>
</div>

<style>
	.loading-capsule {
		display: inline-flex;
		align-items: center;
		gap: 0.5rem;
		max-width: 100%;
		padding: 0.5rem 0.875rem;
		border: 1px solid var(--border);
		border-radius: calc(var(--radius) + 5px);
		background: color-mix(in srgb, var(--foreground) 4%, var(--background));
		color: var(--foreground);
		box-shadow: var(--nav-capsule-shadow);
		font-size: var(--text-xs);
		line-height: 1;
		will-change: opacity, transform;
	}
	.loading-capsule-text {
		display: block;
		line-height: 1;
		white-space: nowrap;
	}
</style>
