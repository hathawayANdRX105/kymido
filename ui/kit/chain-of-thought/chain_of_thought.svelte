<script lang="ts">
	// 思考链根：提供展开状态上下文，内部用 Collapsible。
	import { untrack, type Snippet } from 'svelte'
	import type { HTMLAttributes } from 'svelte/elements'
	import { cn } from '$helper/utils.js'
	import { Collapsible } from '$kit/collapsible/index.js'
	import {
		ChainOfThoughtContext,
		setChainOfThoughtContext,
	} from './chain_of_thought_context.svelte.js'

	interface ChainOfThoughtProps extends HTMLAttributes<HTMLDivElement> {
		open?: boolean
		defaultOpen?: boolean
		onOpenChange?: (open: boolean) => void
		children: Snippet
		class?: string
	}

	let {
		open = $bindable(undefined),
		defaultOpen = false,
		onOpenChange,
		children,
		class: className,
		...restProps
	}: ChainOfThoughtProps = $props()

	// svelte-ignore state_referenced_locally
	const context = new ChainOfThoughtContext({
		isOpen: open !== undefined ? open : untrack(() => defaultOpen),
		onOpenChange,
	})

	// 受控模式：外部 open 变化时同步进上下文（不回传 onOpenChange）。
	$effect(() => {
		if (open !== undefined) {
			context.sync(open)
		}
	})

	setChainOfThoughtContext(context)
</script>

<Collapsible open={context.isOpen} class="w-full" onOpenChange={context.setIsOpen}>
	<div class={cn('w-full space-y-4', className)} {...restProps}>
		{@render children()}
	</div>
</Collapsible>
