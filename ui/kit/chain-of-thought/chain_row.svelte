<script lang="ts">
	// 思考链的一行外壳：左侧 16px 图标列（竖直导轨在这里穿过）+ 8px 间距 + 内容列。
	// 头部、goal 折叠、焦点组、展开后的子条目都走同一个外壳，所以所有图标落在同一列（x=0），
	// 文字从 x=24 开始；in 段从行顶到图标上沿，out 段从图标下沿到行底。
	//
	// 行距只加在行底（上下两行紧挨，相邻两段线因此接成一条）：
	// 不传 gap 时读容器给的 --chain-row-gap（焦点组给组内条目设 8px）。
	// 展开的详情面板走 below：放在内容列里、摘要行下方，不占图标列，竖线不会被遮挡。
	import type { Snippet } from 'svelte'
	import type { HTMLAttributes } from 'svelte/elements'
	import { Icon, type IconName } from '$ui/icon/index.js'
	import { cn } from '$helper/utils.js'
	import { railHasIn, railHasOut, type ChainRail } from './rail.js'
	import { ROW_LINE } from './spacing.js'

	interface ChainRowProps extends HTMLAttributes<HTMLDivElement> {
		icon?: IconName
		/** 图标位置的自定义内容（如运行中的点阵），优先于 icon。 */
		leading?: Snippet
		/** 展开时图标用实心（只有有设计实心版的字形会变，其余保持描边）。 */
		solid?: boolean
		/** 图标边长（px），默认 16。 */
		iconSize?: number
		/** 本行在整份列表里的导轨段；'none' 不画线。 */
		rail?: ChainRail
		/** 与下一行的间距（px）；不传时用容器的 --chain-row-gap。 */
		gap?: number
		/** 行内容（摘要行）。 */
		content?: Snippet
		/** 摘要行下方的展开详情（在内容列里，与文字左对齐）。 */
		below?: Snippet
		/** 行末尾的附加信息（状态点、活动动画）。 */
		trailing?: Snippet
		class?: string
	}

	let {
		icon,
		leading,
		solid = false,
		iconSize = 16,
		rail = 'none',
		gap,
		content,
		below,
		trailing,
		class: className,
		...restProps
	}: ChainRowProps = $props()

	// 图标在内容行里垂直居中；导轨的两段线止于图标上下沿，图标本身是线上的节点。
	const iconTop = $derived(Math.max(0, (ROW_LINE - iconSize) / 2))
	const rowGap = $derived(gap === undefined ? 'var(--chain-row-gap, 0px)' : `${gap}px`)
</script>

<div class={cn('flex gap-2 text-sm', className)} {...restProps}>
	<!-- 图标列贯通整行高度（含底部行距）：两段线不穿过图标，图标本身就是线上的节点。 -->
	<div class="relative flex w-4 shrink-0 justify-center self-stretch">
		{#if railHasIn(rail)}
			<span
				aria-hidden="true"
				data-chain-rail="in"
				class="bg-border absolute top-0 left-1/2 -mx-px w-px"
				style:height="{iconTop}px"
			></span>
		{/if}
		{#if railHasOut(rail)}
			<span
				aria-hidden="true"
				data-chain-rail="out"
				class="bg-border absolute bottom-0 left-1/2 -mx-px w-px"
				style:top="{iconTop + iconSize}px"
			></span>
		{/if}
		<span
			class="relative flex shrink-0 items-center justify-center"
			style:width="{iconSize}px"
			style:height="{iconSize}px"
			style:margin-top="{iconTop}px"
		>
			{#if leading}
				{@render leading()}
			{:else if icon}
				<Icon name={icon} size={iconSize} {solid} />
			{/if}
		</span>
	</div>
	<div class="min-w-0 w-full flex-1" style:padding-bottom={rowGap}>
		<div class="flex w-full min-w-0 items-center gap-2" style:min-height="{ROW_LINE}px">
			<span class="flex min-w-0 flex-1 items-center gap-2">
				{@render content?.()}
			</span>
			{#if trailing}
				<span class="flex shrink-0 items-center gap-2">{@render trailing()}</span>
			{/if}
		</div>
		{#if below}
			<div class="min-w-0" data-chain-below>
				{@render below()}
			</div>
		{/if}
	</div>
</div>
