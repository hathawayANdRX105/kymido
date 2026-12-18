<script lang="ts">
	// ClickableCard — 整卡交互的唯一契约：整张卡片就是
	// 一个按钮（鼠标 + Enter/Space），悬停/聚焦外观集中在一处。
	// 卡片在其中渲染其常规的 Card.Header/Card.Content。边框
	// 静止时隐藏，悬停/聚焦时出现（所有卡片页面共用一条规则）。
	import * as Card from '$kit/card/index.js'
	import { cn } from '$helper/utils.js'
	import type { Snippet } from 'svelte'

	let {
		label,
		onactivate,
		class: className,
		children,
	}: {
		label: string
		onactivate: () => void
		class?: string
		children: Snippet
	} = $props()
</script>

<Card.Root
	class={cn(
		'border-transparent focus-visible:border-ring focus-visible:ring-ring/50 hover:bg-muted/30 cursor-pointer transition-colors focus-visible:ring-2 focus-visible:outline-none',
		className,
	)}
	role="button"
	tabindex={0}
	aria-label={label}
	onclick={onactivate}
	onkeydown={(event) => {
		if (event.key === 'Enter' || event.key === ' ') {
			event.preventDefault()
			onactivate()
		}
	}}
>
	{@render children()}
</Card.Root>

<style>
	/* 整卡交互的悬停边框。Tailwind v4 会把 `hover:` 包进
	 * @media(hover:hover)，而无头环境会报告为不支持；
	 * 未分层的规则可在各处保持行为一致。 */
	:global([data-slot='card'].border-transparent:hover) {
		border-color: var(--border);
	}
</style>
