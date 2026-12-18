<script lang="ts">
	import { cn } from '$helper/utils.js'
	import { t } from '$i18n/index.svelte.js'
	import { EditorBeam } from '$kit/beam/index.js'

	// 步进滑轨编辑器：支持拖拽、键盘微调与点击数值的就地精确编辑。
	let {
		id,
		label,
		value,
		min = 0,
		max = 100,
		sliderMax = max,
		step = 1,
		disabled = false,
		hideLabel = false,
		hideValue = false,
		tickCount,
		formatValue,
		onValueChange,
		onCommit,
		class: className,
	}: {
		id: string
		label: string
		value: number
		min?: number
		max?: number
		sliderMax?: number
		step?: number
		disabled?: boolean
		hideLabel?: boolean
		/** Hide the value/step label beside the track, leaving only the slider. */
		hideValue?: boolean
		/** Tick count; defaults to nine ticks divided into ten equal intervals. */
		tickCount?: number
		/** Formats the displayed value; when provided, the value is read-only. */
		formatValue?: (value: number) => string
		onValueChange: (value: number) => void
		onCommit?: (value: number) => void
		class?: string
	} = $props()

	// 交互状态：轨道引用、拖拽/悬停/焦点、就地编辑与待提交值。
	let track = $state<HTMLDivElement | null>(null)
	let dragging = $state(false)
	let hovering = $state(false)
	let focused = $state(false)
	let editing = $state(false)
	let draft = $state('')
	/// Latest pointer/keyboard value; commit when the interaction ends.
	let pendingValue: number | null = null

	// 派生数据：滑块范围、百分比、刻度、显示文本与可编辑性。
	const sliderLimit = $derived(Math.min(max, sliderMax))
	const sliderRange = $derived(sliderLimit - min)
	const visualValue = $derived(Math.min(sliderLimit, Math.max(min, value)))
	const percentage = $derived(sliderRange > 0 ? ((visualValue - min) / sliderRange) * 100 : 0)
	const active = $derived(dragging || hovering || focused)
	const decimals = $derived((step.toString().split('.')[1] ?? '').length)
	const ticks = $derived(
		tickCount && tickCount > 1
			? Array.from({ length: tickCount }, (_, index) => (index / (tickCount - 1)) * 100)
			: Array.from({ length: 9 }, (_, index) => ((index + 1) / 10) * 100),
	)
	const displayValue = $derived(Number(value.toFixed(decimals)))
	const displayText = $derived(formatValue ? formatValue(value) : String(displayValue))
	const editable = $derived(!formatValue)

	// 事件处理：指针拖拽、键盘微调、就地编辑的提交与取消。
	function roundToStep(next: number) {
		const stepped = Math.round((next - min) / step) * step + min
		return Math.min(max, Math.max(min, Number(stepped.toFixed(decimals))))
	}

	function setFromPointer(clientX: number) {
		if (!track || sliderRange <= 0) return
		const rect = track.getBoundingClientRect()
		const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width))
		const next = roundToStep(min + ratio * sliderRange)
		pendingValue = next
		onValueChange(next)
	}

	function handlePointerDown(event: PointerEvent) {
		if (disabled || editing || !track) return
		if (event.target instanceof Element && event.target.closest('.step-slider-value')) return
		event.preventDefault()
		try {
			track.setPointerCapture(event.pointerId)
		} catch {
			// Synthetic events may lack an active pointer; capture failure does not prevent dragging.
		}
		dragging = true
		setFromPointer(event.clientX)
	}

	function handlePointerMove(event: PointerEvent) {
		if (dragging) setFromPointer(event.clientX)
	}

	function handlePointerEnd() {
		dragging = false
		if (pendingValue === null) return
		onCommit?.(pendingValue)
		pendingValue = null
	}

	function handleKeydown(event: KeyboardEvent) {
		if (disabled || editing) return
		let next: number
		switch (event.key) {
			case 'ArrowRight':
			case 'ArrowUp':
				next = visualValue + step
				break
			case 'ArrowLeft':
			case 'ArrowDown':
				next = visualValue - step
				break
			case 'Home':
				next = min
				break
			case 'End':
				next = sliderLimit
				break
			default:
				return
		}
		event.preventDefault()
		const rounded = roundToStep(next)
		onValueChange(rounded)
		onCommit?.(rounded)
	}

	// Clicking the current value enables exact numeric editing; Enter commits, while blur/Escape cancels.
	function startEditing() {
		if (disabled || !editable) return
		draft = String(displayValue)
		editing = true
	}

	function commitEditing() {
		if (!editing) return
		editing = false
		const parsed = Number.parseFloat(draft)
		// Exact editing intentionally skips slider-step rounding: the input is authoritative,
		// while the slider is only for display and dragging.
		if (Number.isFinite(parsed)) {
			const clamped = Math.min(max, Math.max(min, parsed))
			onValueChange(Number(clamped.toFixed(Math.max(decimals, 4))))
			onCommit?.(clamped)
		}
	}

	function cancelEditing() {
		editing = false
	}

	function handleEditKeydown(event: KeyboardEvent) {
		if (event.key === 'Enter') {
			event.preventDefault()
			commitEditing()
		} else if (event.key === 'Escape') {
			// Cancel inline editing only; do not let dialog-level Escape close the form.
			event.preventDefault()
			event.stopPropagation()
			cancelEditing()
		}
	}
</script>

<!-- 轨道容器：填充、刻度、拇指、标签与就地编辑输入共用一个 role=slider 元素。 -->
<div class={cn('w-full min-w-0 select-none', className)}>
	<EditorBeam enabled={!disabled} active={dragging} class="w-full rounded-(--radius-md)">
		<div
			{id}
			class="step-slider-track"
			bind:this={track}
			role="slider"
			aria-label={label}
			aria-valuemin={min}
			aria-valuemax={max}
			aria-valuenow={displayValue}
			aria-valuetext={displayText}
			aria-disabled={disabled}
			tabindex={editing ? -1 : disabled ? -1 : 0}
			data-dragging={dragging}
			data-active={active}
			data-disabled={disabled}
			data-editing={editing}
			onfocus={() => (focused = true)}
			onblur={() => (focused = false)}
			onpointerdown={handlePointerDown}
			onpointermove={handlePointerMove}
			onpointerup={handlePointerEnd}
			onpointercancel={handlePointerEnd}
			onlostpointercapture={handlePointerEnd}
			onmouseenter={() => (hovering = true)}
			onmouseleave={() => (hovering = false)}
			onkeydown={handleKeydown}
		>
			<div class="step-slider-fill" style:width="{percentage}%"></div>
			<div class="step-slider-ticks" aria-hidden="true">
				{#each ticks as position (position)}
					<div class="step-slider-tick" style:left="{position}%"></div>
				{/each}
			</div>
			<div class="step-slider-thumb" style:--thumb-position="{percentage}%"></div>
			{#if !hideLabel}<span class="step-slider-label">{label}</span>{/if}
			{#if editing}
				<input
					class="step-slider-edit"
					type="number"
					bind:value={draft}
					onblur={cancelEditing}
					onkeydown={handleEditKeydown}
				/>
			{:else if !hideValue}
				{#if editable}
					<button
						type="button"
						class="step-slider-value"
						tabindex={disabled ? -1 : 0}
						aria-label={`${label} ${t('relay.common.range_value')}`}
						onclick={startEditing}
					>
						{displayText}
					</button>
				{:else}
					<span class="step-slider-value" aria-hidden="true">{displayText}</span>
				{/if}
			{/if}
		</div>
	</EditorBeam>
</div>

<style>
	.step-slider-track {
		width: 100%;
		position: relative;
		isolation: isolate;
		height: 2.5rem;
		overflow: hidden;
		border: 1px solid var(--line-default);
		border-radius: var(--radius-md);
		background: var(--background);
		touch-action: none;
		cursor: pointer;
		outline: none;
		transition: border-color 150ms ease;
	}
	.step-slider-track:hover,
	.step-slider-track:focus-visible {
		border-color: var(--line-hover);
	}
	:global([data-theme='light']) .step-slider-track:hover,
	:global([data-theme='light']) .step-slider-track:focus-visible {
		border-color: transparent;
		box-shadow: var(--panel-shadow);
	}
	.step-slider-track[data-dragging='true'] {
		border-color: var(--line-focus);
	}
	@media (prefers-reduced-motion: reduce) {
		.step-slider-track:focus-visible {
			outline: 2px solid var(--line-focus);
			outline-offset: 2px;
		}
	}
	.step-slider-track[data-disabled='true'] {
		cursor: not-allowed;
		opacity: 0.4;
	}
	.step-slider-fill {
		position: absolute;
		inset: 0 auto 0 0;
		border-radius: inherit;
		background: color-mix(in oklch, var(--foreground) 6%, transparent);
		pointer-events: none;
		transition: width 220ms cubic-bezier(0.23, 1, 0.32, 1);
	}
	/* Keep a short easing interval while dragging for smooth pointer following. */
	.step-slider-track[data-dragging='true'] .step-slider-fill {
		transition-duration: 90ms;
	}
	.step-slider-ticks {
		position: absolute;
		inset: 0;
		pointer-events: none;
	}
	.step-slider-tick {
		position: absolute;
		top: 50%;
		width: 1px;
		height: 0.5rem;
		border-radius: 999px;
		background: var(--border);
		transform: translate(-50%, -50%);
	}
	.step-slider-thumb {
		position: absolute;
		top: 50%;
		left: clamp(3px, calc(var(--thumb-position) - 3px), calc(100% - 3px));
		width: 5px;
		height: 1.5rem;
		border-radius: 999px;
		z-index: 2;
		background: color-mix(in oklch, var(--foreground) 90%, transparent);
		opacity: 0.15;
		transform: translateY(-50%) scale(0.8);
		transition:
			left 220ms cubic-bezier(0.23, 1, 0.32, 1),
			opacity 250ms cubic-bezier(0.23, 1, 0.32, 1),
			transform 250ms cubic-bezier(0.23, 1, 0.32, 1);
		pointer-events: none;
	}
	.step-slider-track[data-active='true'] .step-slider-thumb {
		opacity: 0.9;
		transform: translateY(-50%) scale(1);
	}
	.step-slider-track[data-dragging='true'] .step-slider-thumb {
		transition-duration: 90ms;
	}
	.step-slider-label {
		position: absolute;
		z-index: 4;
		top: 50%;
		left: 0.875rem;
		max-width: calc(100% - 5.5rem);
		overflow: hidden;
		color: var(--muted-foreground);
		font-size: var(--text-xs);
		text-overflow: ellipsis;
		white-space: nowrap;
		transform: translateY(-50%);
		pointer-events: none;
	}
	.step-slider-value {
		position: absolute;
		z-index: 4;
		top: 50%;
		right: 0.75rem;
		border: 0;
		padding: 0.125rem 0.25rem;
		border-radius: calc(var(--radius-md) - 2px);
		background: transparent;
		color: var(--foreground);
		font-family: ui-monospace, monospace;
		font-variant-numeric: tabular-nums;
		font-size: var(--text-sm);
		font-weight: 500;
		cursor: text;
		transform: translateY(-50%);
	}
	button.step-slider-value:hover {
		background: color-mix(in oklch, var(--foreground) 8%, transparent);
	}
	button.step-slider-value:focus-visible {
		outline: none;
		box-shadow: inset 0 0 0 1px color-mix(in oklch, var(--foreground) 30%, transparent);
	}
	span.step-slider-value {
		cursor: default;
		pointer-events: none;
	}
	.step-slider-edit {
		appearance: textfield;
		-moz-appearance: textfield;
		text-align: center;
		position: absolute;
		z-index: 5;
		top: 50%;
		right: 0.625rem;
		width: 6rem;
		border: 1px solid var(--line-default);
		border-radius: calc(var(--radius-md) - 2px);
		padding: 0.125rem 0.375rem;
		background: var(--background);
		color: var(--foreground);
		font-family: ui-monospace, monospace;
		font-variant-numeric: tabular-nums;
		font-size: var(--text-sm);
		text-align: center;
		transform: translateY(-50%);
		outline: none;
	}
	.step-slider-edit::-webkit-inner-spin-button,
	.step-slider-edit::-webkit-outer-spin-button {
		-webkit-appearance: none;
		margin: 0;
	}
	.step-slider-edit:focus {
		box-shadow: inset 0 0 0 1px color-mix(in oklch, var(--foreground) 30%, transparent);
	}
</style>
