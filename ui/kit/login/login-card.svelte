<script lang="ts">
	// Presentation only; the auth page owns credentials and session actions.
	import type { Snippet } from 'svelte'
	import { cn } from '$helper/utils.js'
	import { Icon } from '$ui/icon/index.js'

	let {
		title,
		brand = 'Kymido',
		icon = 'shield',
		children,
		footer,
		class: className,
	}: {
		title: string
		brand?: string
		icon?: string
		children: Snippet
		footer?: Snippet
		class?: string
	} = $props()

	const titleId = $props.id()
</script>

<div
	data-slot="login-card"
	role="region"
	aria-labelledby={titleId}
	class={cn(
		'min-w-0 grid w-full max-w-4xl grid-cols-1 overflow-hidden rounded-xl border border-border bg-card panel-shadow',
		'motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-4 motion-safe:duration-500',
		'md:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)] md:grid-rows-[1fr_auto]',
		className,
	)}
>
	<header
		class="relative flex min-w-0 flex-col gap-3 border-b border-border bg-secondary/20 px-6 py-7 sm:px-8 sm:py-9 md:row-span-2 md:border-b-0 md:border-r"
	>
		<div class="flex min-w-0 items-start gap-3">
			<span
				class="grid size-10 shrink-0 place-items-center rounded-lg border border-border bg-card text-muted-foreground"
			>
				<Icon name={icon} size={18} />
			</span>
			<div class="flex min-w-0 flex-col gap-1.5">
				<h1 id={titleId} class="min-w-0 text-xl font-semibold tracking-tight text-foreground sm:text-2xl md:text-3xl">
					{title}
				</h1>
				<span class="min-w-0 text-sm leading-6 text-muted-foreground">{brand}</span>
			</div>
		</div>
	</header>

	<div class="relative min-w-0 px-6 py-6 sm:px-8 sm:py-8">
		{@render children()}
	</div>

	{#if footer}
		<footer class="relative border-t border-border px-6 py-3.5 sm:px-8 md:col-start-2">
			{@render footer()}
		</footer>
	{/if}
</div>