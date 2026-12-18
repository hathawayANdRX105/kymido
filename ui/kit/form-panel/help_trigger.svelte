<script lang="ts">
	import { Icon } from '$ui/icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import * as Popover from '$kit/popover/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { Snippet } from 'svelte'

	let { label, help }: { label: string; help: Snippet } = $props()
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

<Popover.Root bind:open>
	<Popover.Trigger bind:ref={triggerRef}>
		{#snippet child({ props })}
			<IconButton
				{...props}
				aria-label={`${t('relay.common.help')}: ${label}`}
				title={`${t('relay.common.help')}: ${label}`}
				class="h-5 w-5 rounded-sm"
			>
				<Icon name="circle-help" />
			</IconButton>
		{/snippet}
	</Popover.Trigger>
	<Popover.Content align="center" side="top" collisionPadding={8} sideOffset={8} class="max-w-[calc(100vw-2rem)] sm:max-w-72">
		{@render help()}
	</Popover.Content>
</Popover.Root>