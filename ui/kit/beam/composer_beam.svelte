<script lang="ts">
	import Beam from './beam.svelte'
	import { themeState } from '$theme/index.svelte.js'
	import type { ComponentProps } from 'svelte'

	// Composer 三态（边框环由 box-shadow inset 绘制，不占布局，beam 覆盖完整 wrapper）：
	// 1 默认：深色 line-layout 细环、无 beam/阴影；浅色 line-layout 细环 + 轻量小阴影，无 beam。
	// 2 聚焦：深色 line-hover 环 + 慢速全边框 beam（6s）+ 阴影；浅色无可见环 + 中等阴影 + 慢速 beam。
	// 3 运行：深色 line-focus 环 + 快速全边框 beam（1.8s，强度 1.25）+ 阴影；浅色无可见环 + 更大浅阴影 + 快速 beam。
	let { running, focused = false, children, ...rest }: ComponentProps<typeof Beam> & { running: boolean; focused?: boolean } = $props()
	const colorVariant = $derived(themeState.current === 'light' ? 'colorful' : 'mono')
	const staticColors = $derived(themeState.current === 'dark')
	// 浅色沿用 runeglow 暗色生成器的白色高光叠加，避免 colorful 明色模板的黑色扇区。
	const strokeOpacity = 2
	const bloomOpacity = $derived(themeState.current === 'light' ? 1.4 : 1)
</script>

<Beam
	{...rest}
	size="md"
	beamTheme="dark"
	{colorVariant}
	{staticColors}
	duration={running ? 1.8 : 6}
	strength={running ? 1.25 : 1}
	{strokeOpacity}
	borderOnly={false}
	{bloomOpacity}
	activateOnHover={false}
	active={running || focused}
>
	{@render children?.()}
</Beam>
