<script lang="ts" module>
	// 渠道协议按钮组：选中项显示中性勾与弹放动效。
	// 只负责展示与选择，协议列表可由调用方覆盖。
	export const PROTOCOLS = [
		{ label: 'OpenAI Chat', value: 'openai' },
		{ label: 'OpenAI Responses', value: 'openai-responses' },
		{ label: 'Anthropic', value: 'anthropic' },
		{ label: 'Gemini', value: 'gemini' },
		{ label: 'Passthrough', value: 'passthrough' },
	]
</script>

<script lang="ts">
	import { Spring } from 'svelte/motion'
	import { ChoiceButton } from '$kit/form/index.js'

	let {
		value = $bindable('openai'),
		options = PROTOCOLS,
		disabled = false,
	}: {
		value?: string
		options?: { label: string; value: string }[]
		disabled?: boolean
	} = $props()

	// 选中项切换的弹放动效。
	const pop = new Spring(1, { stiffness: 0.2, damping: 0.35 })
	function select(next: string): void {
		value = next
		pop.set(1.12, { instant: true })
		pop.set(1)
	}
</script>

<div class="flex flex-wrap items-center gap-1.5" role="group">
	{#each options as protocol (protocol.value)}
		<ChoiceButton
			label={protocol.label}
			selected={value === protocol.value}
			style={value === protocol.value ? `transform: scale(${pop.current})` : undefined}
			{disabled}
			onclick={() => select(protocol.value)}
		/>
	{/each}
</div>
