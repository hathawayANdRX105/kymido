<script lang="ts">
	import { Tabs as TabsPrimitive } from 'bits-ui'
	import { cn } from '$helper/utils.js'
	import { getTabsContext } from './tabs.svelte'

	let {
		ref = $bindable(null),
		class: className,
		value,
		animated,
		...restProps
	}: TabsPrimitive.ContentProps & {
		/** Overrides this group's animation setting; defaults to Root's animated prop. */
		animated?: boolean
	} = $props()

	const ctx = getTabsContext()
	// Add a subtle active-panel transition with tw-animate-css, without another motion dependency.
	// The motion-safe variant honors the system's reduced-motion preference.
	const isAnimated = $derived(animated ?? ctx.animated())
	const isActive = $derived(ctx.value() === value)
</script>

<TabsPrimitive.Content
	bind:ref
	data-slot="tabs-content"
	class={cn([
		'flex-1 outline-none',
		isAnimated && isActive &&
			'motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-2 motion-safe:duration-300',
		className,
	])}
	value={value}
	{...restProps}
/>

<style>
	/* 切换 Tab 时内容从下方滑入，时长与侧边栏折叠一致（240ms）。
	   bits-ui 保留非激活面板并用 hidden 隐藏；display 从 none 恢复时
	   @starting-style 给出起始帧，再由 CSS 过渡完成出现动画。 */
	:global([data-slot='tabs-content']) {
		opacity: 1;
		translate: 0 0;
		transition:
			opacity 240ms ease-out,
			translate 240ms ease-out;
	}
	:global([data-slot='tabs-content']:not([hidden])) {
		@starting-style {
			opacity: 0;
			translate: 0 8px;
		}
	}
</style>
