<script lang="ts">
	import { cn, type WithElementRef } from "$helper/utils.js";
	import type { HTMLAttributes } from "svelte/elements";

	let {
		ref = $bindable(null),
		class: className,
		children,
		"for": htmlFor,
		...restProps
	}: WithElementRef<HTMLAttributes<HTMLElement>> & { "for"?: string } = $props();
</script>

{#if htmlFor}
	<label
		for={htmlFor}
		bind:this={ref}
		data-slot="field-description"
		class={cn(
			"text-muted-foreground text-xs leading-normal font-normal group-has-[[data-orientation=horizontal]]/field:text-balance",
			"last:mt-0 [[data-variant=legend]+&]:-mt-1.5",
			"[&>a:hover]:text-primary [&>a]:underline [&>a]:underline-offset-4",
			className
		)}
		{...restProps}
	>
		{@render children?.()}
	</label>
{:else}
	<p
		bind:this={ref}
		data-slot="field-description"
		class={cn(
			"text-muted-foreground text-xs leading-normal font-normal group-has-[[data-orientation=horizontal]]/field:text-balance",
			"last:mt-0 [[data-variant=legend]+&]:-mt-1.5",
			"[&>a:hover]:text-primary [&>a]:underline [&>a]:underline-offset-4",
			className
		)}
		{...restProps}
	>
		{@render children?.()}
	</p>
{/if}
