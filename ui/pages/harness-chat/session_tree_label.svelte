<script lang="ts">
	// 会话树标签：会话名称旁边的浅灰小字，比名称小一号，不带背景。
	import { Icon } from '$ui/icon/index.js'

	let {
		icon,
		text,
		class: className = '',
	}: { icon?: string; text?: string; class?: string } = $props()
</script>

<span
	class="inline-flex items-center gap-0.5 text-[0.6875rem] leading-none text-muted-foreground {className}"
>
	{#if icon}<Icon name={icon} size={11} />{/if}
	{#if text}{text}{/if}
</span>
