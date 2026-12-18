<script lang="ts">
	import { tick } from 'svelte'
	import { cn } from '$helper/utils.js'
	import { onlyDigits, otpCells, OTP_DEFAULT_LENGTH, replaceOtpDigit } from './otp.js'

	let {
		value = $bindable(''),
		length = OTP_DEFAULT_LENGTH,
		disabled = false,
		label,
		digitLabel,
		'aria-describedby': ariaDescribedBy,
		class: className,
	}: {
		value?: string
		length?: number
		disabled?: boolean
		/** 整组输入框的无障碍名称。 */
		label: string
		/** 单个数字格的无障碍名称。 */
		digitLabel: (index: number, length: number) => string
		'aria-describedby'?: string
		class?: string
	} = $props()

	let inputs: HTMLInputElement[] = $state([])
	let cells = $derived(otpCells(value, length))

	async function updateDigit(index: number, text: string): Promise<void> {
		const digits = onlyDigits(text)
		if (!digits) {
			value = replaceOtpDigit(value, index, '', length)
			const input = inputs[index]
			if (input) input.value = ''
			return
		}

		value = replaceOtpDigit(value, index, digits[0], length)
		if (digits.length > 1) {
			for (let offset = 1; offset < digits.length && index + offset < length; offset++) {
				value = replaceOtpDigit(value, index + offset, digits[offset], length)
			}
		}
		await tick()
		inputs[Math.min(index + Math.max(digits.length, 1), length - 1)]?.focus()
	}

	function clearDigit(index: number): void {
		value = replaceOtpDigit(value, index, '', length)
	}
</script>

<div
	role="group"
	aria-label={label}
	aria-describedby={ariaDescribedBy}
	data-slot="otp-input"
	class={cn('grid w-full gap-2 sm:gap-2.5', className)}
	style={`grid-template-columns: repeat(${length}, minmax(0, 1fr))`}
>
	{#each cells as char, index (index)}
		<input
			bind:this={inputs[index]}
			value={char}
			type="text"
			inputmode="numeric"
			pattern="[0-9]*"
			maxlength="1"
			autocomplete={index === 0 ? 'one-time-code' : 'off'}
			aria-label={digitLabel(index, length)}
			data-slot="otp-digit"
			{disabled}
			onfocus={(event) => event.currentTarget.select()}
			onclick={(event) => event.currentTarget.select()}
			onpaste={(event) => {
				event.preventDefault()
				void updateDigit(index, event.clipboardData?.getData('text') ?? '')
			}}
			oninput={(event) => void updateDigit(index, event.currentTarget.value)}
			onkeydown={(event) => {
				if (event.key === 'Backspace') {
					event.preventDefault()
					if (cells[index]) clearDigit(index)
					else if (index > 0) {
						clearDigit(index - 1)
						inputs[index - 1]?.focus()
					}
				} else if (event.key === 'Delete') {
					event.preventDefault()
					clearDigit(index)
				} else if (event.key === 'ArrowLeft' && index > 0) {
					event.preventDefault()
					inputs[index - 1]?.focus()
				} else if (event.key === 'ArrowRight' && index + 1 < length) {
					event.preventDefault()
					inputs[index + 1]?.focus()
				}
			}}
			class="h-12 w-full min-w-0 rounded-lg border border-line-default bg-input-surface text-center text-xl font-semibold tabular-nums text-foreground outline-none transition-[border-color,box-shadow,transform] hover:border-line-hover focus-visible:border-line-focus focus-visible:ring-2 focus-visible:ring-line-ring disabled:opacity-50 motion-reduce:transition-none sm:h-14 sm:text-2xl"
		/>
	{/each}
</div>