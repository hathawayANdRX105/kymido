<script lang="ts">
	// 数字滚动：值变化时旧数字上移淡出、新数字从下方滚入；reduced-motion 下直接切换。
	import { cubicOut } from 'svelte/easing'
	import { prefersReducedMotion } from 'svelte/motion'
	import { fly } from 'svelte/transition'

	let {
		value,
		duration = 240,
		label,
		class: className,
	}: {
		value: number
		/** 滚动动画时长（毫秒） */
		duration?: number
		/** 读屏文案；不传时读数字本身 */
		label?: string
		class?: string
	} = $props()
</script>

<span
	class="relative inline-grid overflow-hidden align-bottom leading-none tabular-nums {className}"
	aria-hidden="true"
>
	{#key value}
		<!-- 直接在 {#key} 下挂 transition：包在 {#if} 里会被当成局部 transition，key 变化时不会触发。 -->
		<span
			class="col-start-1 row-start-1"
			in:fly={prefersReducedMotion.current
				? { duration: 0 }
				: { y: 7, duration, easing: cubicOut }}
			out:fly={prefersReducedMotion.current
				? { duration: 0 }
				: { y: -7, duration: duration * 0.75, easing: cubicOut }}
		>
			{value}
		</span>
	{/key}
</span>
<span class="sr-only">{label ?? value}</span>
