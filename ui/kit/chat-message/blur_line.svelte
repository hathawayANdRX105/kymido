<script lang="ts">
	// 单行内容切换：keyValue 变化时才重挂载，用 Svelte blur 做模糊渐入渐出。
	import { cubicOut } from 'svelte/easing'
	import { blur } from 'svelte/transition'

	let {
		text,
		keyValue,
		class: className,
	}: {
		text: string
		keyValue: string | number
		class?: string
	} = $props()
</script>

<span class="relative block h-5 min-w-0 flex-1 overflow-hidden {className}">
	{#key keyValue}
		<span class="absolute inset-0 flex items-center" transition:blur={{ duration: 500, easing: cubicOut }}>
			<span class="min-w-0 flex-1 truncate">{text}</span>
		</span>
	{/key}
</span>

