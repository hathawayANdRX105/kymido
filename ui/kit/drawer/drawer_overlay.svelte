<script lang="ts">
	import { Dialog as DrawerPrimitive } from 'bits-ui'
	import { cn } from '$helper/utils.js'

	let {
		ref = $bindable(null),
		class: className,
		...restProps
	}: DrawerPrimitive.OverlayProps = $props()
</script>

<DrawerPrimitive.Overlay
	bind:ref
	data-slot="drawer-overlay"
	class={cn(
		'bg-background/45 supports-backdrop-filter:backdrop-blur-sm fixed inset-0 z-50 duration-100 data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0',
		className,
	)}
	{...restProps}
/>
