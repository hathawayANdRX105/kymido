<script lang="ts">
	// MiniChart —— 卡片指标的紧凑可视化基础组件（迷你折线、微条形、
	// 状态条、比例槽）。它是纯展示组件（不含业务语义）：
	// 页面传入已经算好的数字。配色使用主题令牌，
	// 因此浅色/深色与中性低饱和度的卡片风格都成立，
	// 无需按页面覆盖。
	import { cn } from '$helper/utils.js'

	let {
		kind = 'line',
		values = [],
		tone = 'default',
		height = 24,
		label = '',
		class: className,
	}: {
		kind?: 'line' | 'bar' | 'status' | 'meter'
		values?: number[]
		tone?: 'default' | 'success' | 'danger'
		height?: number
		label?: string
		class?: string
	} = $props()

	const PAD = 2

	const points = $derived.by(() => {
		const nums = values.filter((v) => Number.isFinite(v))
		if (nums.length === 0) return ''
		if (nums.length === 1) return `0,${height / 2} 100,${height / 2}`
		const min = Math.min(...nums)
		const max = Math.max(...nums)
		const span = max - min
		const usable = height - PAD * 2
		return nums
			.map((value, index) => {
				const x = (index / (nums.length - 1)) * 100
				// 平坦序列落在中线而不是底边。
				const ratio = span === 0 ? 0.5 : (value - min) / span
				const y = height - PAD - ratio * usable
				return `${x.toFixed(2)},${y.toFixed(2)}`
			})
			.join(' ')
	})

	const bars = $derived.by(() => {
		const nums = values.filter((v) => Number.isFinite(v))
		const max = nums.length ? Math.max(...nums) : 0
		return nums.map((value) => (max === 0 ? 0 : Math.max(4, (value / max) * 100)))
	})

	const ratio = $derived(values.length ? Math.min(1, Math.max(0, values[0])) : 0)

	const toneClass = $derived(
		tone === 'success'
			? 'text-foreground/80'
			: tone === 'danger'
				? 'text-destructive/80'
				: 'text-foreground/70',
	)
</script>

{#if kind === 'line'}
	{#if points}
		<svg
			class={cn('block w-full', toneClass, className)}
			viewBox="0 0 100 {height}"
			preserveAspectRatio="none"
			role="img"
			aria-label={label}
		>
			<polyline
				{points}
				fill="none"
				stroke="currentColor"
				stroke-width="1.25"
				stroke-linecap="round"
				stroke-linejoin="round"
				vector-effect="non-scaling-stroke"
			/>
		</svg>
	{:else}
		<div
			class={cn('bg-muted/40 w-full rounded-sm', className)}
			style:height="{height}px"
			aria-label={label}
		></div>
	{/if}
{:else if kind === 'bar'}
	<div
		class={cn('flex w-full items-end gap-[2px]', toneClass, className)}
		style:height="{height}px"
		role="img"
		aria-label={label}
	>
		{#each bars as bar}
			<span
				class="bg-current min-w-0 flex-1 rounded-[1px]"
				style:height="{bar}%"
			></span>
		{/each}
	</div>
{:else if kind === 'status'}
	<div class={cn('flex w-full gap-[2px]', className)} role="img" aria-label={label}>
		{#each values as value}
			<span
				class={cn(
					'h-1.5 min-w-0 flex-1 rounded-[1px]',
					value >= 1 ? 'bg-foreground/40' : value > 0 ? 'bg-foreground/20' : 'bg-destructive/50',
				)}
			></span>
		{/each}
	</div>
{:else}
	<div
		class={cn('bg-muted h-1.5 w-full overflow-hidden rounded-full', className)}
		role="img"
		aria-label={label}
	>
		<div
			class={cn('h-full rounded-full', tone === 'danger' ? 'bg-destructive/70' : 'bg-foreground/50')}
			style:width="{ratio * 100}%"
		></div>
	</div>
{/if}
