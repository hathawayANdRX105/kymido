<script lang="ts">
	// 思考链标题行：整行是折叠触发器。左侧 16px 图标列与下面所有行共用同一列，
	// 展开时该列向下延伸导轨，与列表第一个节点的图标连成一条线。
	import type { Snippet } from 'svelte'
	import type { IconName } from '$ui/icon/index.js'
	import { cn } from '$helper/utils.js'
	import { CollapsibleTrigger } from '$kit/collapsible/index.js'
	import ChainRow from './chain_row.svelte'
	import type { ChainRail } from './rail.js'
	import { GROUP_GAP } from './spacing.js'

	interface ChainOfThoughtHeaderProps {
		/** 图标名（与列表行同一列）。 */
		icon?: IconName
		/** 图标位置的自定义内容（如运行中的点阵）。 */
		leading?: Snippet
		/** 展开时向下延伸的导轨段。 */
		rail?: ChainRail
		/** 图标边长（px），默认 16。 */
		iconSize?: number
		trailing?: Snippet
		children?: Snippet
		class?: string
	}

	let {
		icon,
		leading,
		rail = 'none',
		iconSize = 16,
		trailing,
		children,
		class: className,
	}: ChainOfThoughtHeaderProps = $props()
</script>

<!-- 不加 hover:text-foreground：移动端触屏 hover 粘滞，折叠展开瞬间会闪色。 -->
<CollapsibleTrigger
	class={cn('block w-full text-left text-muted-foreground', className)}
	data-chain-header
>
	<ChainRow {icon} {leading} {rail} {iconSize} {trailing} gap={GROUP_GAP}>
		{#snippet content()}
			<span class="flex min-w-0 flex-1 items-center gap-2 text-left">
				{@render children?.()}
			</span>
		{/snippet}
	</ChainRow>
</CollapsibleTrigger>
