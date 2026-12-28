<script lang="ts">
	// 一个焦点组：可折叠的焦点条目（图标 keyframe，展开时 solid）+ 其下的思考、工具、正文条目。
	// 焦点之间用竖直导轨连接：rail 传入本组在列表里的段（首项 out、中间 both、末项 in），
	// 图标列贯通整组高度（含展开内容），所以折叠/展开都不会断线。
	import type { Snippet } from 'svelte'
	import { t } from '$i18n/index.svelte.js'
	import { ChainOfThoughtStep, chainRailAt, type ChainRail } from '$kit/chain-of-thought/index.js'
	import { ActivityIcon } from './activity/index.js'
	import ChainEntry from './chain_entry.svelte'
	import { activityOfGroup, type ChainFocusGroup } from './chain_work.js'
	import type { ChatDetailLoader } from './types.js'

	let {
		group,
		streaming,
		rail = 'none',
		children: renderText,
		onloaddetail,
	}: {
		group: ChainFocusGroup
		streaming: boolean
		rail?: ChainRail
		children?: Snippet<[string]>
		onloaddetail?: ChatDetailLoader
	} = $props()

	const activity = $derived(activityOfGroup(group))
	const title = $derived(
		group.kind === 'focus' ? group.title || t('kit.chat.untitled_focus') : t('kit.chat.intro'),
	)
	// 运行中的焦点组默认展开（实时看到当前工具与思考）；完成后的组默认收起（先看焦点列表）。
	const defaultOpen = $derived(streaming && group.status === 'active')
</script>

<div data-chain-group={group.kind} data-group-status={group.status}>
	<ChainOfThoughtStep
		icon="keyframe"
		label={title}
		status={group.status === 'active' ? 'active' : 'complete'}
		{defaultOpen}
		{rail}
		expandable={group.parts.length > 0}
		summaryMinHeight={40}
	>
		{#snippet detail()}
			{#if group.brief}
				<span class="shrink-0">·</span>
				<span class="min-w-0 truncate text-muted-foreground" title={group.brief}>{group.brief}</span>
			{/if}
		{/snippet}
		{#snippet trailing()}
			{#if activity}
				<ActivityIcon kind={activity} size={14} active />
			{/if}
		{/snippet}
		<div class="space-y-0">
			{#each group.parts as part, index (part.id)}
				<ChainEntry
					{part}
					active={streaming && group.status === 'active' && part === group.parts.at(-1)}
					{onloaddetail}
					rail={chainRailAt(index, group.parts.length)}
					children={renderText}
				/>
			{/each}
		</div>
	</ChainOfThoughtStep>
</div>
