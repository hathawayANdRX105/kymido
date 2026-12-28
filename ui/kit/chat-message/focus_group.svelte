<script lang="ts">
	// 一个焦点组：可折叠的焦点条目 + 其下的思考、工具、正文条目。
	// 折叠时 focus 图标是 outline，展开后 ChainOfThoughtStep 自动切到 solid。
	import type { Snippet } from 'svelte'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { ChainOfThoughtStep } from '$kit/chain-of-thought/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { ActivityIcon } from './activity/index.js'
	import ChainEntry from './chain_entry.svelte'
	import {
		activityOfGroup,
		countChainParts,
		type ChainFocusGroup,
	} from './chain_work.js'
	import type { ChatDetailLoader } from './types.js'

	let {
		group,
		streaming,
		children: renderText,
		onloaddetail,
	}: {
		group: ChainFocusGroup
		streaming: boolean
		children?: Snippet<[string]>
		onloaddetail?: ChatDetailLoader
	} = $props()

	const counts = $derived(countChainParts(group.parts))
	const activity = $derived(activityOfGroup(group))
	const title = $derived(
		group.kind === 'focus' ? group.title || t('kit.chat.untitled_focus') : t('kit.chat.intro'),
	)
	const statusLabel = $derived(
		group.status === 'active'
			? t('kit.chat.focus_running')
			: group.status === 'done'
				? t('kit.chat.focus_done')
				: group.status === 'cancelled'
					? t('kit.chat.focus_cancelled')
					: t('kit.chat.focus_superseded'),
	)
	// 运行中的焦点组默认展开（实时看到当前工具与思考）；完成后的组默认收起（先看焦点列表）。
	const defaultOpen = $derived(streaming && group.status === 'active')
</script>

<div data-chain-group={group.kind} data-group-status={group.status} class="[&_[data-slot=collapsible-trigger]]:min-h-10">
	<ChainOfThoughtStep
		icon="focus"
		label={title}
		status={group.status === 'active' ? 'active' : 'complete'}
		{defaultOpen}
		expandable={group.parts.length > 0}
	>
		{#snippet detail()}
			{#if group.brief}
				<span class="shrink-0">·</span>
				<span class="min-w-0 truncate text-muted-foreground" title={group.brief}>{group.brief}</span>
			{/if}
		{/snippet}
		{#snippet trailing()}
			<span class="flex shrink-0 items-center gap-2" data-group-trailing>
				{#if activity}
					<ActivityIcon kind={activity} size={14} active />
				{/if}
				{#if counts.reasoning > 0}
					<span
						class="flex shrink-0 items-center gap-1 tabular-nums"
						title={formatKey('kit.chat.think_count', { n: counts.reasoning })}
					>
						<Icon name="brain" size={14} class="size-3.5 text-muted-foreground/80" />
						<span class="text-xs">{counts.reasoning}</span>
					</span>
				{/if}
				{#if counts.tools > 0}
					<span
						class="flex shrink-0 items-center gap-1 tabular-nums"
						title={formatKey('kit.chat.tool_count', { n: counts.tools })}
					>
						<Icon name="wrench" size={14} class="size-3.5 text-muted-foreground/80" />
						<span class="text-xs">{counts.tools}</span>
					</span>
				{/if}
				{#if counts.failedTools > 0}
					<span
						class="flex shrink-0 items-center gap-1 tabular-nums text-destructive"
						title={formatKey('kit.chat.tool_failed_count', { n: counts.failedTools })}
					>
						<Icon name="alert-circle" size={14} class="size-3.5" />
						<span class="text-xs">{counts.failedTools}</span>
					</span>
				{/if}
				<span class="sr-only">{statusLabel}</span>
			</span>
		{/snippet}
		<div class="space-y-3 pt-2">
			{#each group.parts as part (part.id)}
				<ChainEntry
					{part}
					active={streaming && group.status === 'active' && part === group.parts.at(-1)}
					{onloaddetail}
					rail={false}
					children={renderText}
				/>
			{/each}
		</div>
	</ChainOfThoughtStep>
</div>
