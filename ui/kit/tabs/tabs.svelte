<script lang="ts" module>
	import { createContext } from 'svelte'

	// Context is scoped to one Tabs group and shared with its child components.
	export type TabsContext = {
		/** Selected Tab value. */
		value: () => string
		/** Whether this group enables animation (child components may override it). */
		animated: () => boolean
	}

	export const [getTabsContext, setTabsContext] = createContext<TabsContext>()
</script>

<script lang="ts">
	import { Tabs as TabsPrimitive } from 'bits-ui'
	import { cn } from '$helper/utils.js'

	let {
		ref = $bindable(null),
		value = $bindable(''),
		class: className,
		animated = true,
		...restProps
	}: TabsPrimitive.RootProps & { animated?: boolean } = $props()

	setTabsContext({
		value: () => value,
		animated: () => animated,
	})
</script>

<TabsPrimitive.Root
	bind:ref
	bind:value
	data-slot="tabs"
	class={cn(['flex flex-col gap-2', className])}
	{...restProps}
/>
