<script lang="ts">
	// 边框光束基础件：只绘制 ::after 边框光段，内层光晕与 bloom 不参与渲染。
	import { attachBorderBeam, type BorderBeamColorVariant, type BorderBeamHandle } from '@runeglow/svelte/border-beam'
	import type { HTMLAttributes } from 'svelte/elements'
	import type { Snippet } from 'svelte'
	import { untrack } from 'svelte'
	import { prefersReducedMotion } from 'svelte/motion'
	import { cn } from '$helper/utils.js'
	import { themeState } from '$theme/index.svelte.js'

	let {
		enabled = true,
		active = false,
		activateOnHover = true,
		size = 'sm',
		borderOnly = true,
		bloomOpacity = 0,
		beamTheme,
		borderRadius,
		colorVariant,
		staticColors,
		strokeOpacity = 2,
		duration = 2.4,
		strength = 1,
		css,
		class: className,
		children,
		...restProps
	}: HTMLAttributes<HTMLDivElement> & {
		enabled?: boolean
		active?: boolean
		activateOnHover?: boolean
		size?: 'sm' | 'md' | 'line'
		/// 默认只保留边框光段；需要完整 runeglow 光晕时关闭。
		borderOnly?: boolean
		/// bloom 强度；默认 0 以保持输入控件的平面外观。
		bloomOpacity?: number
		/// 覆盖 runeglow 生成时的明暗调色板，不改变站点主题。
		beamTheme?: 'light' | 'dark'
		borderRadius?: number
		colorVariant?: BorderBeamColorVariant
		staticColors?: boolean
		strokeOpacity?: number
		duration?: number
		strength?: number
		css?: string
		children?: Snippet
	} = $props()

	let hovered = $state(false)
	let focused = $state(false)
	let wrapper = $state<HTMLDivElement | null>(null)
	let beamHandle: BorderBeamHandle | null = null

	const beamActive = $derived(
		enabled && (active || focused || (activateOnHover && hovered)) && !prefersReducedMotion.current
	)
	// runeglow 的 ::before 与 bloom 会改变控件内部背景；基础件只保留边框 ::after。
	const borderOnlyCss = `
[data-beam="{id}"]::before,
[data-beam="{id}"][data-active]::before,
[data-beam="{id}"][data-fading]::before,
[data-beam="{id}"] [data-beam-bloom] {
  display: none !important;
}
`
	const beamOptions = $derived({
		size,
		borderRadius,
		theme: beamTheme ?? themeState.current,
		colorVariant: colorVariant ?? (themeState.current === 'light' ? 'colorful' : 'mono'),
		staticColors: staticColors ?? themeState.current === 'dark',
		active: beamActive,
		duration,
		strength,
		css: `${borderOnly ? borderOnlyCss : ''}\n${css ?? ''}`,
	})

	// 挂载一次，后续只更新选项，避免焦点、输入状态与指针捕获被重建打断。
	$effect(() => {
		const el = wrapper
		if (!el) return
		const handle = attachBorderBeam(el, untrack(() => beamOptions))
		beamHandle = handle
		return () => {
			beamHandle = null
			handle.destroy()
		}
	})

	$effect(() => {
		beamHandle?.update(beamOptions)
	})
</script>

<!-- 只有键盘聚焦（:focus-visible）才点亮光束；鼠标/触摸点击聚焦不亮，避免取消选中后仍残留 hover 样式。 -->
<div
	bind:this={wrapper}
	{...restProps}
	style:--beam-stroke-opacity={strokeOpacity}
	style:--beam-bloom-opacity={bloomOpacity}
	class={cn('min-w-0', className)}
	onmouseenter={() => (hovered = true)}
	onmouseleave={() => (hovered = false)}
	onfocusin={(event) =>
		(focused = event.target instanceof Element && event.target.matches(':focus-visible'))}
	onfocusout={() => (focused = false)}
>
	{@render children?.()}
</div>
