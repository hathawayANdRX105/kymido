<script lang="ts">
	// Pair one visible description with one editor or group of choice buttons.
	import { Field, Description as FieldDescription } from '$kit/field/index.js'
	import type { WithElementRef } from '$helper/utils.js'
	import type { HTMLAttributes } from 'svelte/elements'

	let {
		ref = $bindable(null),
		description,
		class: className,
		children,
		...restProps
	}: WithElementRef<HTMLAttributes<HTMLDivElement>> & {
		/** Visible field description; editors must communicate their purpose. */
		description: string
	} = $props()
</script>

<Field bind:ref class="gap-1" aria-label={description} {...restProps}>
	<FieldDescription class={className}>{description}</FieldDescription>
	{@render children?.()}
</Field>
