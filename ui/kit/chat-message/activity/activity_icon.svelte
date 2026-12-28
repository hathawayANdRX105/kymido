<script lang="ts">
	// 活动指示入口：按活动类型选择自绘动画图标。
	import type { ChainActivity } from '../chain_work.js'
	import SearchingRadar from './searching_radar.svelte'
	import WritingLines from './writing_lines.svelte'
	import CodingBrackets from './coding_brackets.svelte'

	let {
		kind,
		size = 16,
		active = true,
		class: className,
		label,
	}: {
		kind: ChainActivity
		size?: number
		active?: boolean
		class?: string
		label?: string
	} = $props()
</script>

{#if kind === 'searching'}
	<SearchingRadar {size} {active} class={className} {label} />
{:else if kind === 'writing'}
	<WritingLines {size} {active} class={className} {label} />
{:else}
	<CodingBrackets {size} {active} class={className} {label} />
{/if}
