<script lang="ts">
	import { cn } from '$helper/utils.js'
	import { ScrollSection } from '$kit/scroll-section/index.js'
	import HelpTrigger from './help_trigger.svelte'
	import type { Snippet } from 'svelte'

	const generatedId = $props.id()
	let {
		id = generatedId,
		title,
		description,
		help,
		helpLabel,
		class: className,
		children,
		...restProps
	}: {
		id?: string
		title?: string
		description?: string
		help?: Snippet
		helpLabel?: string
		class?: string
		children: Snippet
		[key: `data-${string}`]: unknown
	} = $props()
	const titleId = `${generatedId}-heading`
</script>

{#snippet sectionHelp()}
	{#if help}<HelpTrigger label={helpLabel ?? title ?? ''} {help} />{/if}
{/snippet}

<ScrollSection
	{id}
	{title}
	{description}
	{titleId}
	headingSize="compact"
	contentClass="gap-0"
	headingAction={help ? sectionHelp : undefined}
	class={cn('form-section rounded-md border border-transparent bg-transparent p-3', className)}
	{...restProps}
>
	<fieldset
		class="min-w-0 border-0 p-0"
		aria-labelledby={title || description || help ? titleId : undefined}
	>
		<div class="form-fields flex min-w-0 flex-col pt-2">{@render children()}</div>
	</fieldset>
</ScrollSection>

<style>
	.form-fields {
		gap: 1.5rem;
	}
	.form-fields > :global([data-slot='field']:has(> [data-slot='field-description'])) {
		gap: 0.375rem;
	}
	:global(.form-section + .form-section) {
		margin-block-start: 1rem;
	}
</style>
