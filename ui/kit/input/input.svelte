<script lang="ts">
	import {
		EditorBeam,
		editorFocusClass,
		editorHoverClass,
		editorReducedFocusClass,
	} from "$kit/beam/index.js";
	import { cn, type WithElementRef } from "$helper/utils.js";
	import type { HTMLInputAttributes, HTMLInputTypeAttribute } from "svelte/elements";

	type InputType = Exclude<HTMLInputTypeAttribute, "file">;

	type Props = WithElementRef<
		Omit<HTMLInputAttributes, "type"> &
			({ type: "file"; files?: FileList | null } | { type?: InputType; files?: undefined })
	> & {
		/** Styles the beam wrapper; pass layout sizing here when a flex item must expand. */
		wrapperClass?: string;
	};

	let {
		ref = $bindable(null),
		value = $bindable(),
		type,
		files = $bindable(),
		class: className,
		wrapperClass,
		disabled,
		"data-slot": dataSlot = "input",
		...restProps
	}: Props = $props();

	// Keep disabled inputs from activating the beam.
	const beamEnabled = $derived(!disabled);
</script>

{#snippet inputControl()}
{#if type === "file"}
	<input
		bind:this={ref}
		data-slot={dataSlot}
		class={cn(
			"dark:bg-input/30 border border-line-default  aria-invalid:ring-destructive/20 dark:aria-invalid:ring-destructive/40 aria-invalid:border-destructive dark:aria-invalid:border-destructive/50 disabled:bg-input/50 dark:disabled:bg-input/80 h-8 rounded-lg bg-input-surface px-2.5 py-1 text-sm transition-colors file:h-6 file:text-sm file:font-medium aria-invalid:ring-3 w-full min-w-0 outline-none file:inline-flex file:border-0 file:bg-transparent file:text-foreground placeholder:text-muted-foreground disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-50",
			editorHoverClass,
			editorFocusClass,
			editorReducedFocusClass,
			className
		)}
		type="file"
		bind:files
		bind:value
		{disabled}
		{...restProps}
	/>
{:else}
	<input
		bind:this={ref}
		data-slot={dataSlot}
		class={cn(
			"dark:bg-input/30 border border-line-default  aria-invalid:ring-destructive/20 dark:aria-invalid:ring-destructive/40 aria-invalid:border-destructive dark:aria-invalid:border-destructive/50 disabled:bg-input/50 dark:disabled:bg-input/80 h-8 rounded-lg bg-input-surface px-2.5 py-1 text-sm transition-colors file:h-6 file:text-sm file:font-medium aria-invalid:ring-3 w-full min-w-0 outline-none file:inline-flex file:border-0 file:bg-transparent file:text-foreground placeholder:text-muted-foreground disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-50",
			editorHoverClass,
			editorFocusClass,
			editorReducedFocusClass,
			className
		)}
		{type}
		bind:value
		{disabled}
		{...restProps}
	/>
{/if}
{/snippet}

{#if dataSlot === "input-group-control"}
	{@render inputControl()}
{:else}
	<EditorBeam enabled={beamEnabled} class={wrapperClass}>
		{@render inputControl()}
	</EditorBeam>
{/if}
