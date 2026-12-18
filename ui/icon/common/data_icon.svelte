<script lang="ts">
	// 数据图标：同名入口，字形懒加载（见 ./glyph_slot.svelte）。
	import GlyphSlot from './glyph_slot.svelte'
	import { GLYPH_LOADERS } from './glyphs.js'
	import type { DataIconName } from '../catalog.js'

	type Props = {
		name: DataIconName
		size?: number
		class?: string
		'aria-hidden'?: boolean
		title?: string
	}

	let { name, size = 16, class: className, 'aria-hidden': ariaHidden, title }: Props = $props()
	const loadable = $derived(name in GLYPH_LOADERS)
</script>

{#if loadable}
	<GlyphSlot {name} {size} class={className} label={title} hidden={ariaHidden ?? title === undefined} />
{/if}
