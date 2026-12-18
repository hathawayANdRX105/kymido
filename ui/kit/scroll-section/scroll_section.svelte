<script lang="ts">
	import type { Snippet } from 'svelte'
	import type { HTMLAttributes } from 'svelte/elements'
	import { cn } from '$helper/utils.js'

	const generatedId = $props.id()
	let {
		id = generatedId,
		title,
		description,
		titleId,
		headingAction,
		headingSize = 'default',
		contentClass,
		class: className,
		children,
		...restProps
	}: HTMLAttributes<HTMLElement> & {
		title?: string
		description?: string
		titleId?: string
		headingAction?: Snippet
		headingSize?: 'default' | 'compact'
		contentClass?: string
		children: Snippet
	} = $props()
	const resolvedHeadingId = $derived(titleId ?? `${id}-heading`)
</script>

<section
	{id}
	data-scroll-section
	data-scroll-section-active="false"
	class={cn(
		'scroll-section flex min-w-0 flex-col gap-4',
		className,
	)}
	{...restProps}
>
	<header id={!title && !description ? resolvedHeadingId : undefined} class="flex min-w-0 flex-col gap-2">
		<div class="flex min-w-0 items-center gap-1.5">
			{#if title}
				<h2
					id={resolvedHeadingId}
					class={cn(
						'min-w-0 truncate font-medium text-foreground',
						headingSize === 'compact' ? 'text-sm' : 'text-lg sm:text-xl',
					)}
				>
					<span data-scroll-section-title>{title}</span>
				</h2>
			{/if}
			{#if headingAction}{@render headingAction()}{/if}
		</div>
	</header>
	{#if description}
		<p
			id={!title ? resolvedHeadingId : undefined}
			class="text-sm leading-relaxed text-muted-foreground"
		>
			{description}
		</p>
	{/if}
	<div
		data-scroll-section-content
		class={cn('scroll-section-body flex min-w-0 flex-col gap-4', contentClass)}
	>
		{@render children()}
	</div>
</section>
