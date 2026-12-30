<script lang="ts">
	// 活动指示入口：按活动类型选择动图；未知类型回退到 coding。
	// 类型定义在本目录（activity_kind.ts），不 import 业务模块。
	import type { ActivityKind } from './activity_kind.js'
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
		kind: ActivityKind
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
