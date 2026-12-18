<script lang="ts" module>
	export type CounterSize = 'sm' | 'default' | 'lg'
</script>

<script lang="ts">
	// Counter：一行三列数值步进器（减 / 输入 / 加），尺寸与 Button 的 size 对齐。
	import { Icon } from '$ui/icon/index.js'
	import { cn } from '$helper/utils.js'
	import type { HTMLInputAttributes } from 'svelte/elements'

	let {
		value = $bindable(0),
		min = 0,
		max = Number.MAX_SAFE_INTEGER,
		step = 1,
		size = 'default',
		disabled = false,
		id,
		class: className,
		label,
		validateValue,
		decreaseLabel,
		increaseLabel,
		...restProps
	}: {
		value?: number
		min?: number
		max?: number
		step?: number
		size?: CounterSize
		disabled?: boolean
		id?: string
		class?: string
		label?: string
		/** 拒绝无效值；校验失败时保留当前值。 */
		validateValue?: (value: number) => boolean
		decreaseLabel: string
		increaseLabel: string
	} & Omit<HTMLInputAttributes, 'value' | 'min' | 'max' | 'step' | 'size' | 'disabled' | 'type' | 'class' | 'id'> = $props()

	const sizes: Record<CounterSize, { root: string; button: string; input: string }> = {
		sm: { root: 'h-7 w-24', button: 'w-7', input: 'text-xs' },
		default: { root: 'h-8 w-28', button: 'w-8', input: 'text-sm' },
		lg: { root: 'h-9 w-32', button: 'w-9', input: 'text-sm' },
	}

	function clamp(next: number): number {
		return Math.min(max, Math.max(min, next))
	}

	function commit(next: number): boolean {
		const clamped = clamp(next)
		if (validateValue && !validateValue(clamped)) return false
		value = clamped
		return true
	}

	function adjust(delta: number): void {
		if (disabled) return
		commit(value + delta)
	}

	function applyInput(event: Event): void {
		const input = event.currentTarget as HTMLInputElement
		const parsed = input.valueAsNumber
		if (!Number.isFinite(parsed)) return
		commit(parsed)
		// 钳制或拒绝后即使响应值未变，输入框也必须显示实际提交的值。
		input.value = String(value)
	}

	function finishInput(event: FocusEvent & { currentTarget: EventTarget & HTMLInputElement }): void {
		event.currentTarget.value = String(value)
		restProps.onblur?.(event)
	}
</script>

<div
	data-slot="counter"
	class={cn(
		'border-line-default bg-input-surface inline-grid grid-cols-[auto_1fr_auto] items-stretch overflow-hidden rounded-lg border',
		sizes[size].root,
		disabled && 'opacity-50',
		className
	)}
>
	<button
		type="button"
		class={cn(
			'hover:bg-muted text-muted-foreground flex items-center justify-center border-e transition-colors disabled:pointer-events-none disabled:opacity-50',
			sizes[size].button
		)}
		aria-label={decreaseLabel}
		title={decreaseLabel}
		{disabled}
		onclick={() => adjust(-step)}
	>
		<Icon name="minus" size={14} />
	</button>
	<input
		{id}
		type="number"
		{min}
		{max}
		{step}
		{disabled}
		{...restProps}
		{value}
		aria-label={label}
		oninput={applyInput}
		onblur={finishInput}
		class={cn(
			'w-full min-w-0 border-0 bg-transparent px-1 text-center outline-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none',
			sizes[size].input
		)}
	/>
	<button
		type="button"
		class={cn(
			'hover:bg-muted text-muted-foreground flex items-center justify-center border-s transition-colors disabled:pointer-events-none disabled:opacity-50',
			sizes[size].button
		)}
		aria-label={increaseLabel}
		title={increaseLabel}
		{disabled}
		onclick={() => adjust(step)}
	>
		<Icon name="plus" size={14} />
	</button>
</div>
