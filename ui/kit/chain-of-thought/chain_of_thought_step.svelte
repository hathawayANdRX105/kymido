<script lang="ts">
	// 思考链步骤：左侧图标列（竖直导轨穿过图标）+ 右侧摘要行与可折叠内容。
	// 折叠本体复用 kit Collapsible（bits-ui 原语），继续使用它提供的键盘交互与
	// aria-expanded/aria-controls；内容在内层用 Svelte slide 双向过渡。
	import type { Snippet } from 'svelte'
	import { cubicOut } from 'svelte/easing'
	import { slide } from 'svelte/transition'
	import type { HTMLAttributes } from 'svelte/elements'
	import { Icon, type IconName } from '$ui/icon/index.js'
	import { cn } from '$helper/utils.js'
	import * as Collapsible from '$kit/collapsible/index.js'
	import { getChainOfThoughtContext } from './chain_of_thought_context.svelte.js'
	import { railHasIn, railHasOut, type ChainRail } from './rail.js'

	interface ChainOfThoughtStepProps extends HTMLAttributes<HTMLDivElement> {
		icon?: IconName
		label?: string
		/** 摘要行末尾的补充信息（如工具状态徽标）。 */
		trailing?: Snippet
		/** 摘要行内嵌内容（如思考过程实时单行）。 */
		detail?: Snippet
		status?: 'complete' | 'active' | 'pending'
		children?: Snippet
		/** 初始展开状态（运行中的焦点组默认展开）。 */
		defaultOpen?: boolean
		/** false 时不渲染折叠触发器与面板，只显示摘要行（如思考过程单行播报）。 */
		expandable?: boolean
		/** 左侧竖直导轨段：相邻步骤用 in/out/both 连成一条线；单条传 none。 */
		rail?: ChainRail
		/** 摘要行最小高度（px）；设置后图标按该行垂直居中。 */
		summaryMinHeight?: number
		class?: string
		delay?: number
		/** 本步骤开合变化通知；展开时按需取全文用。 */
		onOpenChange?: (open: boolean) => void
	}

	let {
		icon = 'circle',
		label,
		trailing,
		detail,
		status = 'complete',
		children,
		defaultOpen = false,
		expandable = true,
		rail = 'none',
		summaryMinHeight = 0,
		class: className,
		delay,
		onOpenChange,
		...restProps
	}: ChainOfThoughtStepProps = $props()

	const context = getChainOfThoughtContext()
	let isVisible = $state(false)
	// 本步骤自己的开合状态；不可折叠时不渲染触发器，状态保持 false。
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
	// 图标在摘要行里垂直居中：默认 20px 行高（上移 2px），设了最小高度时按该高度居中。
	const iconTop = $derived(summaryMinHeight > 0 ? Math.max(0, (summaryMinHeight - 16) / 2) : 2)
</script>

<!-- 摘要行内容：可折叠时作为触发器内容，不可折叠时直接展示，两处保持同一排版。 -->
{#snippet summary()}
	<span class="flex min-w-0 flex-1 items-center gap-2">
		{#if label}
			<div class={cn('min-w-0 truncate', detail ? 'shrink-0' : 'flex-1')} title={label}>
				{label}
			</div>
		{/if}
		{#if detail}
			{@render detail()}
		{/if}
	</span>
	{#if trailing}
		{@render trailing()}
	{/if}
{/snippet}

<div
	data-chain-step
	class={cn(
		'flex gap-2 text-sm transition-all duration-300 ease-out',
		statusStyles[status],
		isVisible ? 'translate-y-0 opacity-100' : 'translate-y-2 opacity-0',
		className,
	)}
	{...restProps}
>
	<!-- 图标列贯通整步高度（含展开内容）：in 段从行顶连到图标上沿，out 段从图标下沿连到行底。
	     两段不穿过图标，图标本身就是线上的节点。 -->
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
				style:top="{iconTop + 16}px"
			></span>
		{/if}
		<span class="relative flex size-4 shrink-0 justify-center" style:margin-top="{iconTop}px">
			<Icon name={icon} size={16} class="size-4" solid={stepOpen} />
		</span>
	</div>
	<div class="min-w-0 w-full flex-1 pb-2">
		{#if children && expandable}
			<Collapsible.Root
				open={stepOpen}
				onOpenChange={(open) => {
					stepOpen = open
					onOpenChange?.(open)
				}}
				class="max-w-full"
			>
				<!-- 折叠触发器：复用 kit Collapsible.Trigger（bits-ui 原语，自带
				     aria-controls / aria-expanded 与点击/键盘处理），保留原 summary
				     的摘要行布局。 -->
				<Collapsible.Trigger
					class="flex w-full min-w-0 max-w-full cursor-pointer items-center gap-2 text-left"
					style={summaryMinHeight > 0 ? `min-height: ${summaryMinHeight}px` : undefined}
				>
					{@render summary()}
				</Collapsible.Trigger>
				<!-- forceMount 保留 bits-ui 控制的面板节点；内层按 stepOpen 由 Svelte 负责进出场。 -->
				<Collapsible.Content forceMount class="min-w-0 max-w-full overflow-hidden">
					{#if stepOpen}
						<div
							class="min-w-0 max-w-full"
							transition:slide={{ duration: reduceMotion ? 0 : 250, easing: cubicOut }}
						>
							{@render children()}
						</div>
					{/if}
				</Collapsible.Content>
			</Collapsible.Root>
		{:else}
			<div
				class="flex min-w-0 max-w-full items-center gap-2"
				style:min-height={summaryMinHeight > 0 ? `${summaryMinHeight}px` : undefined}
			>
				{@render summary()}
			</div>
		{/if}
	</div>
</div>
