<script lang="ts">
	// StatusDot —— 用于卡片头部的一位状态指示器（启用 / 禁用 / 降级）。
	// 启用 = 成功绿（两套主题下都可读），警告 = 图表琥珀色，
	// 完成 = 信息蓝，关闭 = 弱化灰，错误 = 危险色。
	import { cn } from '$helper/utils.js'

	type StatusDotState = 'on' | 'off' | 'warning' | 'error' | 'info'

	function stateClass(value: StatusDotState): string {
		switch (value) {
			case 'on':
				return 'bg-success'
			case 'warning':
				return 'bg-chart-3'
			case 'info':
				return 'bg-accent-blue'
			case 'off':
				return 'bg-muted-foreground/50'
			case 'error':
				return 'bg-destructive'
		}
	}

	let {
		state = 'on',
		label = '',
		class: className,
		style,
	}: {
		state?: StatusDotState
		label?: string
		class?: string
		style?: string
	} = $props()
</script>

<span
	class={cn('inline-block size-2 shrink-0 rounded-full', stateClass(state), className)}
	role="status"
	aria-label={label}
	title={label}
	{style}
></span>
