<script lang="ts">
	import Beam from './beam.svelte'
	import type { ComponentProps } from 'svelte'

	let { children, ...rest }: ComponentProps<typeof Beam> = $props()
</script>

<Beam {...rest}>
	{@render children?.()}
</Beam>
