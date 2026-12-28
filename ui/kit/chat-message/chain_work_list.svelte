<script lang="ts">
	// 工作记录列表：goal 主线目标 + 一串 focus 折叠组。
	// 没有 goal/focus 的旧消息保持平铺条目，不强行套「开始」分组。
	import type { Snippet } from 'svelte'
	import ChainEntry from './chain_entry.svelte'
	import FocusGroup from './focus_group.svelte'
	import { chainRailAt } from '$kit/chain-of-thought/index.js'
	import type { ChainWork } from './chain_work.js'
	import type { ChatDetailLoader } from './types.js'

	let {
		work,
		streaming,
		children,
		onloaddetail,
	}: {
		work: ChainWork
		streaming: boolean
		children?: Snippet<[string]>
		onloaddetail?: ChatDetailLoader
	} = $props()

	const flat = $derived(
		!work.goal &&
			work.groups.length === 1 &&
			work.groups[0]?.kind === 'intro',
	)
</script>

{#if flat && work.groups[0]}
	{#each work.groups[0].parts as part, index (part.id)}
		<ChainEntry
			{part}
			active={streaming && part === work.groups[0].parts.at(-1)}
			{children}
			{onloaddetail}
			rail={chainRailAt(index, work.groups[0].parts.length)}
		/>
	{/each}
{:else}
	{#each work.groups as group, index (group.id)}
		<FocusGroup
			{group}
			{streaming}
			{children}
			{onloaddetail}
			rail={chainRailAt(index, work.groups.length)}
		/>
	{/each}
{/if}
