<script lang="ts">
	// ActionGlyph —— 三态里的单个图标位。
	//
	// 给一个字形名就渲染它；转圈由调用方用内联 SVG 或字形名自行提供。
	// 字形走 $ui/icon/common/glyph_cache.ts 懒加载；未就绪时占同等尺寸，避免布局跳动。
	import { loadGlyph } from '$ui/icon/common/glyph_cache.js'
	import { cn } from '$helper/utils.js'
	import type { Component } from 'svelte'

	let {
		name,
		size = 14,
		class: className,
	}: {
		name?: string
		size?: number
		class?: string
	} = $props()

	let Glyph = $state<Component<Record<string, unknown>> | null>(null)

	$effect(() => {
		const target = name
		if (!target) return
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
	<Glyph {size} animated={false} class={className} />
{:else}
	<span
		class={cn('inline-block shrink-0', className)}
		style:width="{size}px"
		style:height="{size}px"
		aria-hidden="true"
	></span>
{/if}