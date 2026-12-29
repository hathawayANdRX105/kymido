<script lang="ts">
	// 工作记录列表：第一个节点是 goal 折叠行（主线目标），其后是各个 focus 折叠组。
	// 所有行共用一列图标、一条竖线：列表上方是头部那一行，所以首行向上连。
	// 没有 goal/focus 的旧消息保持平铺条目，不强行套分组。
	import type { Snippet } from 'svelte'
	import ChainEntry from './chain_entry.svelte'
	import ChainGoalRow from './chain_goal_row.svelte'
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

	const flat = $derived(!work.goal && work.groups.length === 1 && work.groups[0]?.kind === 'intro')
	// 运行中：头部那一行是最新进度，展开列表的第一个节点就是 goal 折叠行，其后是各焦点组。
	// 完成后：goal 移到头部那一行（单行省略，展开换行完整显示），列表从焦点组开始，不再重复。
	const showGoalRow = $derived(Boolean(work.goal) && streaming)
	const topCount = $derived((showGoalRow ? 1 : 0) + work.groups.length)
	const goalIndex = 0
	const firstGroupIndex = $derived(showGoalRow ? 1 : 0)
</script>

{#if flat && work.groups[0]}
	{#each work.groups[0].parts as part, index (part.id)}
		<ChainEntry
			{part}
			active={streaming && part === work.groups[0].parts.at(-1)}
			{children}
			{onloaddetail}
			rail={chainRailAt(index, work.groups[0].parts.length, true)}
		/>
	{/each}
{:else}
	{#if work.goal && showGoalRow}
		<ChainGoalRow goal={work.goal} rail={chainRailAt(goalIndex, topCount, true)} />
	{/if}
	{#each work.groups as group, index (group.id)}
		<FocusGroup
			{group}
			{streaming}
			{children}
			{onloaddetail}
			rail={chainRailAt(firstGroupIndex + index, topCount, true)}
			tail={firstGroupIndex + index === topCount - 1}
		/>
	{/each}
{/if}
