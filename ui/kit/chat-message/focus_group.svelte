<script lang="ts">
	// 一个焦点组：可折叠的焦点条目 + 其下的思考、工具、正文条目。
	// 整份列表只有一列图标：子条目也是整行（图标 x=0、文字 x=24），所以焦点图标和子条目图标
	// 在同一列，由同一列的导轨串成一条线。rail 是本组在列表里的段。
	//
	// 收起时焦点行单行省略（标题 · 简要）；展开时换行显示完整的标题与简要，
	// 子条目以 nested 方式接在行下（整行，不缩进，图标回到同一列）。
	// 行距：组内条目之间 8px；焦点行与它展开内容之间也是 8px；
	// 收起时焦点行到下一个顶层节点 16px，末条子条目到下一组同样补到 16px。
	import type { Snippet } from 'svelte'
	import { cn } from '$helper/utils.js'
	import { t } from '$i18n/index.svelte.js'
	import {
		ChainOfThoughtStep,
		childRailAt,
		ENTRY_GAP,
		GROUP_GAP,
		type ChainRail,
	} from '$kit/chain-of-thought/index.js'
	import { ActivityIcon } from './activity/index.js'
	import ChainEntry from './chain_entry.svelte'
	import { activityOfGroup, type ChainFocusGroup } from './chain_work.js'
	import type { ChatDetailLoader } from './types.js'

	let {
		group,
		streaming,
		rail = 'none',
		tail = false,
		gap = GROUP_GAP,
		children: renderText,
		onloaddetail,
	}: {
		group: ChainFocusGroup
		streaming: boolean
		rail?: ChainRail
		/** 本组是整份列表的最后一个节点：展开后末条子条目在此收尾。 */
		tail?: boolean
		/** 收起时本组到下一个顶层节点的间距（px）。 */
		gap?: number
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
		status={group.status === 'active' ? 'active' : 'complete'}
		{defaultOpen}
		{rail}
		expandable={group.parts.length > 0}
		{gap}
		nested
	>
		{#snippet detail(open)}
			<!-- 收起时单行省略；展开时换行显示完整的标题与简要（文字在内容列里，竖线在图标列，互不遮挡）。 -->
			<span
				class={cn('min-w-0 flex-1', open ? 'break-words' : 'truncate')}
				title={group.brief ? `${title} · ${group.brief}` : title}
				data-focus-summary
			>
				{title}{#if group.brief}{' · '}<span class="text-muted-foreground">{group.brief}</span>{/if}
			</span>
		{/snippet}
		{#snippet trailing()}
			{#if activity}
				<ActivityIcon kind={activity} size={14} active />
			{/if}
		{/snippet}
		<div class="min-w-0">
			{#each group.parts as part, index (part.id)}
				<!-- 行距写在包裹层上（--chain-row-gap），行自己读取，导轨仍穿过这段距离。
				     组内条目 8px；末条后面还有别的组时补到 16px，最后一个组不再留白。 -->
				<div
					style:--chain-row-gap="{index < group.parts.length - 1
						? ENTRY_GAP
						: tail
							? 0
							: GROUP_GAP}px"
				>
					<ChainEntry
						{part}
						active={streaming && group.status === 'active' && part === group.parts.at(-1)}
						{onloaddetail}
						rail={childRailAt(index, group.parts.length, tail)}
						children={renderText}
					/>
				</div>
			{/each}
		</div>
	</ChainOfThoughtStep>
</div>
