<script lang="ts">
	import SliderEditor from './slider_editor.svelte'
	import { parseNumericInput, type NumericInput } from '$helper/number_input.js'
	import { cn } from '$helper/utils.js'

	let {
		id,
		label,
		value = $bindable(0),
		min = 0,
		max = 100,
		step = 1,
		sliderMax = max,
		sliderStep = step,
		disabled = false,
		hideLabel = false,
		class: className,
	}: {
		id: string
		label: string
		value?: NumericInput
		min?: number
		max?: number
		step?: number
		sliderMax?: number
		sliderStep?: number
		disabled?: boolean
		hideLabel?: boolean
		class?: string
	} = $props()

	const parsed = $derived(parseNumericInput(value))
	const numericValue = $derived(parsed === null ? min : parsed)
</script>

<div class={cn('flex w-full min-w-0 flex-col gap-2', className)}>
	<SliderEditor
		id={`${id}-range`}
		{label}
		value={numericValue}
		{min}
		max={max}
		{sliderMax}
		step={sliderStep}
		{disabled}
		{hideLabel}
		onValueChange={(next) => (value = next)}
	/>
</div>