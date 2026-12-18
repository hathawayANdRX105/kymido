<script lang="ts">
	import { onDestroy, tick, type Snippet } from 'svelte'
	import { Tween } from 'svelte/motion'
	import { cubicOut } from 'svelte/easing'

	type MotionPreset = 'rise' | 'fade' | 'slide' | 'scale' | 'blur'

	let {
		token,
		preset = 'rise',
		duration = 260,
		distance = 8,
		as: tag = 'div',
		class: className = '',
		children,
	}: {
		token: string | number
		preset?: MotionPreset
		duration?: number
		distance?: number
		/** 渲染的元素；放进按钮等只能包含短语内容的容器时用 span。 */
		as?: 'div' | 'span'
		class?: string
		children: Snippet
	} = $props()

	const reduceMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
	let reducedMotion = $state(reduceMotionQuery.matches)
	const entrance = new Tween(0, { easing: cubicOut })
	let generation = 0
	let frame = 0

	function updateMotionPreference() {
		reducedMotion = reduceMotionQuery.matches
	}

	$effect(() => {
		void token
		const current = ++generation
		void entrance.set(0, { duration: 0 })
		frame = requestAnimationFrame(() => {
			frame = 0
			void tick().then(() => {
				if (current !== generation) return
				void entrance.set(1, { duration: reducedMotion ? 0 : duration })
			})
		})
		return () => {
			if (frame) cancelAnimationFrame(frame)
			frame = 0
		}
	})

	function transform(): string {
		if (preset === 'slide') return `translate3d(${(1 - entrance.current) * distance}px, 0, 0)`
		if (preset === 'scale') return `scale(${0.96 + entrance.current * 0.04})`
		if (preset === 'rise') return `translate3d(0, ${(1 - entrance.current) * distance}px, 0) scale(${0.98 + entrance.current * 0.02})`
		return 'none'
	}

	reduceMotionQuery.addEventListener('change', updateMotionPreference)
	onDestroy(() => {
		generation++
		reduceMotionQuery.removeEventListener('change', updateMotionPreference)
		void entrance.set(entrance.current, { duration: 0 })
	})
</script>

<svelte:element
	this={tag}
	class={`motion-swap ${className}`}
	style:opacity={entrance.current}
	style:transform={transform()}
	style:filter={preset === 'blur' ? `blur(${(1 - entrance.current) * 3}px)` : 'none'}
>
	{@render children()}
</svelte:element>

<style>
	.motion-swap {
		will-change: opacity, transform, filter;
	}
</style>
