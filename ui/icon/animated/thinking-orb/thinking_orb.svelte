<script lang="ts">
	// 思考动画：基于 runeglow 的点阵球体指示器（canvas）。
	// 负责把选项映射到 canvas 并在卸载时销毁动画循环。
	// SV-12 例外：runeglow 是本 PR 审查记录的既定动效依赖，仅此组件使用；
	// 其余动效仍用 svelte/transition 与 tw-animate-css。
	import { untrack } from 'svelte'
	import {
		attachThinkingOrb,
		thinkingOrbView,
		type ThinkingOrbHandle,
		type ThinkingOrbOptions,
	} from 'runeglow/thinking-orbs'

	// state 与 $state rune 重名，本地改名。
	let {
		state: orbState = 'working',
		size = 64,
		theme = 'auto',
		speed,
		paused,
		color,
		dots,
		dotSize,
		opts,
		frame,
		label,
		class: className,
	}: ThinkingOrbOptions & { label?: string; class?: string } = $props()

	const options = $derived<ThinkingOrbOptions>({
		state: orbState,
		size,
		theme,
		speed,
		paused,
		color,
		dots,
		dotSize,
		opts,
		frame,
	})
	const view = $derived(thinkingOrbView(options))
	const style = $derived(
		Object.entries(view.style)
			.map(([key, value]) => `${key}: ${value}`)
			.join('; '),
	)

	let canvas: HTMLCanvasElement | null = $state(null)
	let orb: ThinkingOrbHandle | null = null

	$effect(() => {
		if (!canvas) return
		orb = attachThinkingOrb(canvas, untrack(() => options))
		return () => {
			orb?.destroy()
			orb = null
		}
	})
	$effect(() => {
		orb?.update(options)
	})
</script>

<span role="img" aria-label={label ?? view.label} class={className}>
	<canvas bind:this={canvas} {style}></canvas>
</span>
