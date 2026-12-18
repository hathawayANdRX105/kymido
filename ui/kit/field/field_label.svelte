<script lang="ts">
	import { Label } from '$kit/label/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import * as Popover from '$kit/popover/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { cn } from '$helper/utils.js'
	import type { Snippet } from 'svelte'
	import type { ComponentProps } from 'svelte'

	let {
		ref = $bindable(null),
		class: className,
		help,
		helpLabel,
		children,
		...restProps
	}: ComponentProps<typeof Label> & { help?: Snippet; helpLabel?: string } = $props()
	let open = $state(false)
	let triggerRef = $state<HTMLElement | null>(null)

	$effect(() => {
		if (!open) return
		const close = () => (open = false)
		const scroll = (event: Event) => {
			if (triggerRef && event.target instanceof Node && triggerRef.contains(event.target)) return
			close()
		}
		window.addEventListener('resize', close)
		document.addEventListener('scroll', scroll, true)
		return () => {
			window.removeEventListener('resize', close)
			document.removeEventListener('scroll', scroll, true)
		}
	})
</script>

<div class="flex w-fit max-w-full items-center gap-1.5">
	<Label
		bind:ref
		data-slot="field-label"
		class={cn(
			'group/field-label peer/field-label flex w-fit gap-2 leading-snug group-data-[disabled=true]/field:opacity-50',
			'has-[>[data-slot=field]]:w-full has-[>[data-slot=field]]:flex-col has-[>[data-slot=field]]:rounded-md has-[>[data-slot=field]]:border [&>*]:data-[slot=field]:p-4',
			'has-data-[state=checked]:bg-primary/5 has-data-[state=checked]:border-primary dark:has-data-[state=checked]:bg-primary/10',
			className,
		)}
		{...restProps}
	>
		{@render children?.()}
	</Label>
	{#if help}
		<Popover.Root bind:open>
			<Popover.Trigger bind:ref={triggerRef}>
				{#snippet child({ props })}
					<IconButton
						{...props}
						aria-label={`${t('relay.common.help')}: ${helpLabel ?? String(restProps.for ?? '')}`}
						title={`${t('relay.common.help')}: ${helpLabel ?? String(restProps.for ?? '')}`}
						class="h-5 w-5 shrink-0 rounded-sm"
					>
						<Icon name="circle-help" />
					</IconButton>
				{/snippet}
			</Popover.Trigger>
			<Popover.Content align="center" side="top" collisionPadding={8} sideOffset={8} class="max-w-[calc(100vw-2rem)] sm:max-w-72">
				{@render help()}
			</Popover.Content>
		</Popover.Root>
	{/if}
</div>