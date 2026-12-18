<script lang="ts" module>
	import { createContext } from 'svelte'

	/** Shares the list variant with triggers in the same Tabs group when they do not specify one. */
	export type TabsListContext = {
		variant: () => TabsListVariant
	}

	export type TabsListVariant = 'default' | 'compact'
	export const [getTabsListContext, setTabsListContext, hasTabsListContext] = createContext<TabsListContext>()
</script>

<script lang="ts">
	import { Tabs as TabsPrimitive } from 'bits-ui'
	import { cn } from '$helper/utils.js'
	import { tv } from 'tailwind-variants'

	const listVariants = tv({
		base: "text-muted-foreground inline-flex w-fit items-center",
		variants: {
			variant: {
				default: "bg-muted h-9 justify-center rounded-lg p-[3px]",
				compact: "h-auto justify-start gap-1 rounded-none bg-transparent p-0",
			},
		},
	});

	let {
		ref = $bindable(null),
		class: className,
		variant = "default",
		...restProps
	}: TabsPrimitive.ListProps & { variant?: TabsListVariant } = $props();

	setTabsListContext({
		variant: () => variant,
	})
</script>

<TabsPrimitive.List
	bind:ref
	data-slot="tabs-list"
	data-variant={variant}
	class={cn([listVariants({ variant }), className])}
	{...restProps}
/>
