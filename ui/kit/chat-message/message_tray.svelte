<script lang="ts">
	// 消息底部动作托盘：桌面悬停/聚焦显形，移动端由消息面板点按展开。
	// 不画边框或背景，动作图标直接落在消息下方。
	import { cn } from '$helper/utils.js'
	import CopyButton from './copy_button.svelte'

	let {
		text,
		open = false,
		class: className,
	}: {
		text: string
		open?: boolean
		class?: string
	} = $props()
</script>

<div
	class={cn(
		'flex items-center gap-1 transition-opacity',
		open ? 'opacity-100' : 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100',
		className,
	)}
>
	<CopyButton {text} />
</div>
