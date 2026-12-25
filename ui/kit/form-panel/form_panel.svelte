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
		<div class="form-fields flex min-w-0 flex-col">{@render children()}</div>
	</fieldset>
</ScrollSection>

<style>
	/* 表单间距：大标题→内容 16px（ScrollSection gap-4），字段块之间 8px。
	   描述→控件 4px 由 Field 自身管（带描述时 has-[>field-description]:gap-1），
	   这里不再用外层选择器覆盖，也不允许描述带负边距。 */
	.form-fields {
		gap: 0.5rem;
	}
	:global(.form-section + .form-section) {
		margin-block-start: 1rem;
	}
</style>
