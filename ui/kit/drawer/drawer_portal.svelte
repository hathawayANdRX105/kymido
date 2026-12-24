<script lang="ts">
	import { Dialog as DrawerPrimitive } from 'bits-ui'

	let { ...restProps }: DrawerPrimitive.PortalProps = $props()
</script>

<DrawerPrimitive.Portal {...restProps} />
