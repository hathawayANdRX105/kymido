<script lang="ts">
	// 思考链标题行：可选图标 + 标题；整行都是折叠触发器，不显示展开箭头。
	import type { Snippet } from 'svelte'
	import { cn } from '$helper/utils.js'
	import { t } from '$i18n/index.svelte.js'
	import { CollapsibleTrigger } from '$kit/collapsible/index.js'

	interface ChainOfThoughtHeaderProps {
		/** 自定义左侧图标；不传则不占图标位。 */
		icon?: Snippet
		children?: Snippet
		class?: string
	}

	let { icon, children, class: className }: ChainOfThoughtHeaderProps = $props()
</script>

<!-- 不加 hover:text-foreground：移动端触屏 hover 粘滞，折叠展开瞬间会闪色。 -->
<CollapsibleTrigger
	class={cn('text-muted-foreground flex min-h-10 w-full items-center gap-2 text-sm', className)}
>
	{#if icon}
		{@render icon()}
	{/if}
	<span class="min-w-0 flex-1 text-left">
		{#if children}
			{@render children()}
		{:else}
			{t('kit.chat.chain')}
		{/if}
	</span>
</CollapsibleTrigger>
