<script lang="ts">
	// GlyphSlot —— 懒加载字形的公共渲染器。
	//
	// 首帧渲染一个等尺寸占位（不留布局跳动），加载完成后替换成真图标。
	// 所有具体入口（Icon / ActionIcon / DataIcon / NavigationIcon）共用它，
	// 保证行为与尺寸语义只有一处实现。
	import type { Component } from 'svelte'
	import { loadGlyph } from './glyph_cache.js'
	import { cn } from '$helper/utils.js'

	let {
		name,
		size = 16,
		class: className,
		style,
		label,
		hidden,
		solid,
	}: {
		name: string
		size?: number
		class?: string
		/// 直接落在 svg 上的样式；需要压过按钮里 `[&_svg]:size-4` 的兜底尺寸时用。
		style?: string
		/// 可达名称：给出时图标对读屏可见。
		label?: string
		/// 装饰性图标对读屏隐藏；未给 label 时默认隐藏。
		hidden?: boolean
		/// 实心字形：折叠状态的一级菜单用它强调。
		solid?: boolean
	} = $props()

	let Glyph = $state<Component<Record<string, unknown>> | null>(null)

	const ariaHidden = $derived(hidden ?? label === undefined)

	$effect(() => {
		const target = name
		let live = true
		void loadGlyph(target).then((component) => {
			if (live) Glyph = component
		})
		return () => {
			live = false
		}
	})
</script>

{#if Glyph}
	<Glyph {size} {solid} animated={false} class={className} style={style} aria-hidden={ariaHidden} title={label} />
{:else}
	<span
		class={cn('inline-block shrink-0', className)}
		role={label ? 'img' : undefined}
		aria-label={label}
		aria-hidden={ariaHidden}
		style:width="{size}px"
		style:height="{size}px"
	></span>
{/if}