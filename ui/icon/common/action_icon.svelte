<script lang="ts">
	// 动作图标：同名入口，字形懒加载（见 ./glyph_slot.svelte）。
	// 名称类型收窄到动作分组，避免把导航/数据图标误用到按钮上。
	import GlyphSlot from './glyph_slot.svelte'
	import { GLYPH_LOADERS } from './glyphs.js'
	import type { ActionIconName } from '../catalog.js'

	type Props = {
		name: ActionIconName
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