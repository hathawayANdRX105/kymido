<script lang="ts">
	import { cn, type WithElementRef, type WithoutChildren } from "$helper/utils.js";
	import type { HTMLTextareaAttributes } from "svelte/elements";
	import {
		EditorBeam,
		editorFocusClass,
		editorHoverClass,
		editorReducedFocusClass,
	} from "$kit/beam/index.js";

	let {
		ref = $bindable(null),
		value = $bindable(),
		class: className,
		wrapperClass,
		disabled,
		"data-slot": dataSlot = "textarea",
		beam,
		...restProps
	}: WithoutChildren<WithElementRef<HTMLTextareaAttributes>> & {
		beam?: boolean;
		/** Styles the beam wrapper; pass layout sizing here when a flex item must expand. */
		wrapperClass?: string;
	} = $props();

	// Default from the input-group slot; explicit values (such as beam={false} in the chat composer) take precedence.
	const beamEnabled = $derived(beam ?? dataSlot !== "input-group-control");
	// Keep disabled text areas from activating the beam.
	const beamOn = $derived(beamEnabled && !disabled);
</script>

{#snippet textareaControl()}
	<textarea
		bind:this={ref}
		data-slot={dataSlot}
		class={cn(
			"dark:bg-input/30 border border-line-default  aria-invalid:ring-destructive/20 dark:aria-invalid:ring-destructive/40 aria-invalid:border-destructive dark:aria-invalid:border-destructive/50 disabled:bg-input/50 dark:disabled:bg-input/80 rounded-lg bg-input-surface px-2.5 py-2 text-sm transition-colors aria-invalid:ring-3 flex field-sizing-content min-h-16 w-full outline-none placeholder:text-muted-foreground disabled:cursor-not-allowed disabled:opacity-50",
			editorHoverClass,
			editorFocusClass,
			editorReducedFocusClass,
			className
		)}
		bind:value
		{disabled}
		{...restProps}
	></textarea>
{/snippet}

{#if beamEnabled}
	<EditorBeam enabled={beamOn} class={cn("w-full rounded-lg", wrapperClass)}>
		{@render textareaControl()}
	</EditorBeam>
{:else}
	{@render textareaControl()}
{/if}
