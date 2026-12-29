<script lang="ts">
	// 思考链步骤：一行外壳（ChainRow，图标列）+ 展开内容。
	// 展开内容有两种位置：
	//   - 详情面板（默认）：渲染在内容列里（ChainRow 的 below），从文字列开始，不占图标列，竖线不会被遮挡；
	//   - 嵌套子条目（nested）：整行渲染在外壳之外，图标同样在 x=0，与父行共用同一条竖线。
	// 折叠本体复用 kit Collapsible（bits-ui 原语），继续使用它提供的键盘交互与
	// aria-expanded/aria-controls。
	//
	// 行距只加在行底：收起时用 gap（同组条目 8px、跨 focus 16px），
	// 嵌套子条目展开时本行与第一个子条目之间固定 ENTRY_GAP。
	import type { Snippet } from 'svelte'
	import { cubicOut } from 'svelte/easing'
	import { slide } from 'svelte/transition'
	import type { HTMLAttributes } from 'svelte/elements'
	import type { IconName } from '$ui/icon/index.js'
	import { cn } from '$helper/utils.js'
	import * as Collapsible from '$kit/collapsible/index.js'
	import ChainRow from './chain_row.svelte'
	import { getChainOfThoughtContext } from './chain_of_thought_context.svelte.js'
	import { railWithOut, type ChainRail } from './rail.js'
	import { ENTRY_GAP } from './spacing.js'

	interface ChainOfThoughtStepProps extends HTMLAttributes<HTMLDivElement> {
		icon?: IconName
		label?: string
		/** 图标位置的自定义内容（如运行中的点阵），优先于 icon。 */
		leading?: Snippet
		/** 摘要行末尾的附加信息（如状态点、活动动画）。 */
		trailing?: Snippet
		/** 摘要行内嵌内容（如思考过程实时单行）；参数为当前是否展开。 */
		detail?: Snippet<[boolean]>
		status?: 'complete' | 'active' | 'pending'
		/** 展开内容：默认是内容列里的详情面板；nested 时是嵌套子条目。 */
		children?: Snippet
		/** children 是嵌套子条目：整行渲染在外壳之外，而不是内容列里的详情面板。 */
		nested?: boolean
		/** 初始展开状态（运行中的焦点组默认展开）。 */
		defaultOpen?: boolean
		/** false 时不渲染折叠触发器与面板，只显示摘要行。 */
		expandable?: boolean
		/** 左侧竖直导轨段：相邻行用 in/out/both 连成一条线；单独一行传 none。 */
		rail?: ChainRail
		/** 收起时与下一行的间距（px）；同一 focus 内的条目 8，跨 focus 16。不传则用容器的 --chain-row-gap。 */
		gap?: number
		class?: string
		delay?: number
		/** 本步骤开合变化通知；展开时按需取全文用。 */
		onOpenChange?: (open: boolean) => void
	}

	let {
		icon = 'circle',
		label,
		leading,
		trailing,
		detail,
		status = 'complete',
		children,
		nested = false,
		defaultOpen = false,
		expandable = true,
		rail = 'none',
		gap,
		class: className,
		delay,
		onOpenChange,
		...restProps
	}: ChainOfThoughtStepProps = $props()

	const context = getChainOfThoughtContext()
	let isVisible = $state(false)
	// svelte-ignore state_referenced_locally
	let stepOpen = $state(defaultOpen)

	const statusStyles = {
		complete: 'text-muted-foreground',
		active: 'text-muted-foreground',
		pending: 'text-muted-foreground/50',
	}

	$effect(() => {
		if (context.isOpen) {
			const timer = setTimeout(() => {
				isVisible = true
			}, delay ?? 0)
			return () => clearTimeout(timer)
		} else {
			isVisible = false
		}
	})

	const reduceMotion =
		typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches
	const hasBody = $derived(Boolean(children) && expandable)
	// 展开后内容接在行下：本行必须有一段向下的线，否则父子之间会断开。
	const rowRail = $derived(hasBody && stepOpen ? railWithOut(rail) : rail)
	// 嵌套子条目展开时行下紧跟第一个子条目（8px）；其余情况按层级给（同组 8、跨组 16），
	// 未指定时交给容器变量：焦点组给组内条目设 8px。
	const rowGap = $derived(hasBody && nested && stepOpen ? ENTRY_GAP : gap)
</script>

{#snippet summary()}
	{#if label}
		<div
			class={cn(
				'min-w-0',
				detail ? 'shrink-0' : 'flex-1',
				stepOpen && !detail ? 'break-words' : 'truncate',
			)}
			title={label}
		>
			{label}
		</div>
	{/if}
	{#if detail}
		{@render detail(stepOpen)}
	{/if}
{/snippet}

{#snippet panelContent()}
	{#if stepOpen}
		<div
			class="min-w-0"
			transition:slide={{ duration: reduceMotion ? 0 : 250, easing: cubicOut }}
		>
			{@render children?.()}
		</div>
	{/if}
{/snippet}

{#snippet stepBelow()}
	{#if hasBody && !nested}
		{@render panelContent()}
	{/if}
{/snippet}

<ChainRow
	data-chain-step
	{icon}
	{leading}
	{trailing}
	solid={hasBody && stepOpen}
	rail={rowRail}
	gap={rowGap}
	below={hasBody && !nested ? stepBelow : undefined}
	class={cn(
		'transition-all duration-300 ease-out',
		statusStyles[status],
		isVisible ? 'translate-y-0 opacity-100' : 'translate-y-2 opacity-0',
		className,
	)}
	{...restProps}
>
	{#snippet content()}
		{#if hasBody}
			<Collapsible.Root
				open={stepOpen}
				onOpenChange={(open) => {
					stepOpen = open
					onOpenChange?.(open)
				}}
				class="min-w-0 flex-1"
			>
				<!-- 折叠触发器：复用 kit Collapsible.Trigger（bits-ui 原语，自带
				     aria-controls / aria-expanded 与点击/键盘处理）。 -->
				<Collapsible.Trigger
					class="flex w-full min-w-0 max-w-full cursor-pointer items-center gap-2 text-left"
				>
					{@render summary()}
				</Collapsible.Trigger>
			</Collapsible.Root>
		{:else}
			{@render summary()}
		{/if}
	{/snippet}
</ChainRow>

{#if hasBody && nested}
	<!-- 子条目在整行之外展开：每条都是整行，图标回到 x=0，与父行共用同一条竖线。 -->
	<div
		class={cn(
			'grid min-w-0 transition-[grid-template-rows] duration-250 ease-out',
			isVisible ? 'opacity-100' : 'opacity-0',
		)}
		style:grid-template-rows={stepOpen ? '1fr' : '0fr'}
		inert={!stepOpen}
	>
		<div class="min-h-0 min-w-0 overflow-hidden">
			{#if stepOpen}
				<div
					class="min-w-0"
					style:--chain-row-gap="{ENTRY_GAP}px"
					transition:slide={{ duration: reduceMotion ? 0 : 250, easing: cubicOut }}
				>
					{@render children?.()}
				</div>
			{/if}
		</div>
	</div>
{/if}
