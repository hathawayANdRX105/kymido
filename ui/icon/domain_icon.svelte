<script lang="ts">
	// 导航域图标：cat-* 走猫形，其余走普通 pulso 字形注册表。
	import { CatIcon } from './cat/index.js'
	import { Icon } from './common/index.js'

	let {
		name,
		size = 20,
		class: className,
		hover = false,
	}: {
		name: string
		size?: number
		class?: string
		hover?: boolean
	} = $props()
</script>

{#if name.indexOf('cat-') === 0}
	<CatIcon {name} {size} class={className} {hover} />
{:else}
	<Icon name={name} size={size} class={className} />
{/if}
