<script lang="ts">
	// Icon —— 唯一的图标入口（名称 + 渲染来源）。
	//
	// 每个消费方都走这里（`<Icon name="chevron-right" />`）而不是直接导入图标库：
	// - 普通静态字形：./glyph_slot.svelte 懒加载 PulsoIcon 的单个 chunk；
	// - `renderer`（猫形等自绘图标）：直接交给注入的组件。
	import GlyphSlot from './glyph_slot.svelte'
	import { GLYPH_LOADERS } from './glyphs.js'
	import type { Component } from 'svelte'

	let { name, size = 16, class: className, style, solid, renderer, ...rest }: {
		name: string
		size?: number
		class?: string
		/// 直接落在 svg 上的样式；调用方需要压过按钮里 `[&_svg]:size-4` 的兜底尺寸时给。
		style?: string
		/// 实心字形：图标库按该属性切换描边/填充。
		solid?: boolean
		renderer?: Component<{ name: string; size?: number; class?: string; style?: string; solid?: boolean }>
	} = $props()

	const Renderer = $derived(renderer)
	/// 只有登记在加载器表里的名称才走懒加载；其余名称不渲染任何东西。
	const loadable = $derived(name in GLYPH_LOADERS)
</script>

{#if Renderer}
	<Renderer {name} {size} class={className} style={style} {solid} {...rest} />
{:else if loadable}
	<GlyphSlot {name} {size} {solid} class={className} style={style} {...rest} />
{/if}
