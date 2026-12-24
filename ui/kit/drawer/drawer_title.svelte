<script lang="ts">
	import { Dialog as DrawerPrimitive } from 'bits-ui'
	import { cn } from '$helper/utils.js'

	let {
		ref = $bindable(null),
		class: className,
		...restProps
	}: DrawerPrimitive.TitleProps = $props()
</script>

<DrawerPrimitive.Title
	bind:ref
	data-slot="drawer-title"
	class={cn('text-foreground text-base font-medium', className)}
	{...restProps}
/>
