<script lang="ts">
	// SummaryChip —— 页面头部的一项统计：一个小型弱化圆点，
	// 外加一个徽章承载「类型 数值」，字号与页面描述一致。
	import { StatusDot } from '$kit/status-dot/index.js'
	import { cn } from '$helper/utils.js'

	let {
		type,
		value,
		class: className,
	}: {
		type: string
		value: number | string
		class?: string
	} = $props()
</script>

<span class={cn('inline-flex items-center', className)}>
	<span class={cn('text-muted-foreground inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium tabular-nums')}>
		<StatusDot state="off" class="size-1.5" label={type} />
		<span class="font-normal">{type}</span>
		<span>{value}</span>
	</span>
</span>
