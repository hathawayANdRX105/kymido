<script lang="ts">
	// BadgeList — 用于实体卡片的中性、紧凑徽章行。
	//
	// 两种模式：
	// - 窗口模式：渲染 `maxRows` 行，最后一行预留一个位置给
	//   溢出徽章，因此裁剪绝不会把它藏起来；
	// - `showAll`：渲染所有条目，按 `perRow` 切分为多行，并以一个
	//   显示总数的计数徽章收尾。
	// 行默认换行（因此完整名称总能放下）；`wrap={false}` 恢复
	// 不换行 + 裁剪的行为。
	//
	// 条目可以是 `{ label, value }` 对。label 在
	// `maxLabelChars` 处截断，而 value 保持可见：右侧的比例
	// 绝不能和左侧的长名称一起被裁剪。
	import { Badge } from '$kit/badge/index.js'
	import { CountBadge } from '$kit/count-badge/index.js'
	import { cn } from '$helper/utils.js'

	interface BadgeListItem {
		label: string
		value: string
	}

	let {
		items,
		maxRows = 5,
		perRow = 3,
		showAll = false,
		emptyLabel = '',
		total,
		truncate = true,
		wrap = true,
		showTotal = false,
		maxLabelChars,
		class: className,
	}: {
		items: (string | BadgeListItem)[]
		maxRows?: number
		perRow?: number
		/** 渲染每个条目；计数徽章仍显示总数。 */
		showAll?: boolean
		emptyLabel?: string
		/** 设置后，计数徽章显示总数。 */
		total?: number
		/** 保持长名称完整（由调用方选择能放下的行宽）。 */
		truncate?: boolean
		/** 让行换行而非裁剪（与 showAll 配合使用）。 */
		wrap?: boolean
		/** 即使没有溢出也显示总数徽章。 */
		showTotal?: boolean
		/** `{ label, value }` 条目左侧 label 的字符预算。 */
		maxLabelChars?: number
		class?: string
	} = $props()

	const layout = $derived.by(() => {
		if (items.length === 0) return { rows: [] as (string | BadgeListItem)[][], rest: 0 }
		if (showAll) {
			const rows: (string | BadgeListItem)[][] = []
			for (let index = 0; index < items.length; index += perRow) {
				rows.push(items.slice(index, index + perRow))
			}
			return { rows, rest: 0 }
		}
		const capacity = maxRows * perRow
		const overflow = items.length > capacity
		const visibleCount = overflow ? capacity - 1 : items.length
		const visible = items.slice(0, visibleCount)
		const rest = items.length - visible.length
		const rows: (string | BadgeListItem)[][] = []
		for (let index = 0; index < visible.length; index += perRow) {
			rows.push(visible.slice(index, index + perRow))
		}
		return { rows, rest }
	})

	function itemKey(item: string | BadgeListItem): string {
		return typeof item === 'string' ? item : `${item.label}\u0000${item.value}`
	}

	function itemLabel(item: string | BadgeListItem): string {
		return typeof item === 'string' ? item : item.label
	}

	function truncateLabel(label: string): string {
		if (maxLabelChars === undefined) return label
		const chars = Array.from(label)
		return chars.length > maxLabelChars ? `${chars.slice(0, maxLabelChars).join('')}…` : label
	}
</script>

{#if items.length === 0}
	{#if emptyLabel}
		<span class="text-muted-foreground text-[0.65rem]">{emptyLabel}</span>
	{:else if showAll && total !== undefined}
		<CountBadge value={total} />
	{/if}
{:else}
	<div class={cn('space-y-1', className)}>
		{#each layout.rows as row, rowIndex (`row-${rowIndex}-${row.map(itemKey).join('\u0000')}`)}
			<div class={cn(wrap ? "flex flex-wrap gap-1" : "flex flex-nowrap gap-1 overflow-hidden")}>
				{#each row as item, itemIndex (`item-${rowIndex}-${itemKey(item)}-${itemIndex}`)}
					{@const label = itemLabel(item)}
					<Badge
						variant="secondary"
						class={cn(
							'min-w-0 rounded-sm px-1.5 py-0 text-[0.65rem] font-normal',
							typeof item === 'string'
								? truncate
									? 'max-w-24 min-w-0 truncate'
									: 'w-fit shrink-0'
								: 'max-w-full shrink justify-between gap-2',
						)}
					>
						{#if typeof item === 'string'}
							{truncateLabel(item)}
						{:else}
							<span class="min-w-0 truncate">{truncateLabel(label)}</span>
							<span class="shrink-0 font-mono tabular-nums">{item.value}</span>
						{/if}
					</Badge>
				{/each}
				{#if layout.rest > 0 && rowIndex === layout.rows.length - 1}
					<CountBadge
						value={total !== undefined ? `${layout.rest}/${total}` : layout.rest}
						mode="plus"
					/>
				{:else if (showAll || showTotal) && rowIndex === layout.rows.length - 1 && total !== undefined}
					<CountBadge value={total} />
				{/if}
			</div>
		{/each}
	</div>
{/if}
