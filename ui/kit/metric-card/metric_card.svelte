<script lang="ts">
	// MetricCard —— 仪表盘分区卡片（shadcn dashboard-01 的 section-cards
	// 模式）：标签在数值上方，可选的趋势徽章放在卡片操作区，
	// 底部两行（摘要行 + 弱化说明行）。所有数字都由页面预先格式化，
	// 本组件只负责排版。
	import * as Card from '$kit/card/index.js'
	import { Badge } from '$kit/badge/index.js'
	import { DataIcon } from '$ui/icon/index.js'
	import { cn } from '$helper/utils.js'
	import type { Snippet } from 'svelte'
	import { getSkeletonLoading, Skeleton } from '$kit/skeleton/index.js'

	// Card.Title/Card.Description 已随作用域骨架化：这里补上徽章与底部两行。
	const skeletonLoading = getSkeletonLoading()
	const loading = $derived(skeletonLoading())

	let {
		label,
		value,
		trend,
		headline,
		note,
		icon,
		class: className,
	}: {
		label: string
		value: string
		/** 头部徽章：展示文案，以及它所承载的箭头方向。 */
		trend?: { text: string; direction: 'up' | 'down' | 'flat' }
		/** 底部强调行；同时承载趋势箭头。 */
		headline?: string
		/** 底部弱化行。 */
		note?: string
		/** 在标签之后渲染的额外部件。 */
		icon?: Snippet
		class?: string
	} = $props()

	// `flat` 让徽章不带箭头，而不是强行断言某个方向。
	const arrowName = $derived(
		trend?.direction === 'up'
			? 'trending-up'
			: trend?.direction === 'down'
				? 'trending-down'
				: null,
	)
</script>

<Card.Root class={cn('@container/card', className)}>
	<Card.Header>
		<Card.Description class="flex items-center gap-1.5 text-xs">
			{label}
			{@render icon?.()}
		</Card.Description>
		<Card.Title class="text-2xl font-semibold tabular-nums @[250px]/card:text-3xl">
			{value}
		</Card.Title>
		{#if loading}
			<Card.Action>
				<Skeleton class="h-5 w-14 rounded-full" />
			</Card.Action>
		{:else if trend}
			<Card.Action>
				<Badge variant="outline">
					{#if arrowName}
						<DataIcon name={arrowName} size={12} />
					{/if}
					{trend.text}
				</Badge>
			</Card.Action>
		{/if}
	</Card.Header>
	{#if loading}
		<Card.Footer class="flex-col items-start gap-1.5 text-sm">
			<Skeleton class="h-3.5 w-32 max-w-full" />
			<Skeleton class="h-3 w-24 max-w-full" />
		</Card.Footer>
	{:else if headline || note}
		<Card.Footer class="flex-col items-start gap-1.5 text-sm">
			{#if headline}
				<div class="line-clamp-1 flex items-center gap-1.5 font-medium">
					{headline}
					{#if arrowName}
						<DataIcon name={arrowName} size={16} />
					{/if}
				</div>
			{/if}
			{#if note}
				<div class="text-muted-foreground line-clamp-1 text-xs">{note}</div>
			{/if}
		</Card.Footer>
	{/if}
</Card.Root>
