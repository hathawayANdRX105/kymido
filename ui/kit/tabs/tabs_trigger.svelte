<script lang="ts">
	import { Tabs as TabsPrimitive } from 'bits-ui'
	import { cn } from '$helper/utils.js'
	import { tv } from 'tailwind-variants'
	import { getTabsListContext, hasTabsListContext } from './tabs_list.svelte'

	const triggerVariants = tv({
		base: 'focus-visible:border-ring focus-visible:ring-ring/50 focus-visible:outline-ring inline-flex items-center justify-center gap-1.5 whitespace-nowrap transition-[color,box-shadow] focus-visible:ring-[3px] focus-visible:outline-1 disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*="size-"])]:size-4',
		variants: {
			variant: {
				default: 'data-[state=active]:bg-background dark:data-[state=active]:text-foreground dark:data-[state=active]:border-input dark:data-[state=active]:bg-input/30 text-foreground dark:text-muted-foreground h-[calc(100%-1px)] flex-1 rounded-md border border-transparent px-2 py-1 text-sm font-medium data-[state=active]:shadow-sm',
				compact: 'min-h-7 flex-none rounded px-3 py-1 text-xs font-medium text-muted-foreground hover:text-foreground data-[state=active]:bg-muted data-[state=active]:text-foreground',
			},
		},
	})

	let {
		ref = $bindable(null),
		class: className,
		variant,
		...restProps
	}: TabsPrimitive.TriggerProps & {
		variant?: 'default' | 'compact'
	} = $props()

	const listCtx = hasTabsListContext() ? getTabsListContext() : undefined
	// Use the list's variant when provided; otherwise retain the existing default style.
	// Bits UI drives selected-state styles; CSS animations honor reduced motion.
	const resolvedVariant = $derived(variant ?? listCtx?.variant() ?? 'default')
</script>

<TabsPrimitive.Trigger
	bind:ref
	data-slot="tabs-trigger"
	class={cn([triggerVariants({ variant: resolvedVariant }), className])}
	{...restProps}
/>
