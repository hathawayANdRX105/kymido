<script lang="ts">
	import { NavigationIcon } from '$ui/icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { useSidebar } from "./context.svelte.js"
	import { cn } from "$helper/utils.js"
	import type { ComponentProps } from "svelte"

	let {
		ref = $bindable(null),
		class: className,
		onclick,
		...restProps
	}: ComponentProps<typeof IconButton> & {
		onclick?: (e: MouseEvent) => void
	} = $props()

	const sidebar = useSidebar();
</script>

	<IconButton
		bind:ref
		data-sidebar="trigger"
		data-slot="sidebar-trigger"
		class={cn(className)}
		type="button"
		aria-label={t('sidebar.toggle')}
		onclick={(e) => {
			onclick?.(e)
			sidebar.toggle()
		}}
		{...restProps}
	>
		<NavigationIcon name="panel-left" size={16} />
		<span class="sr-only">{t('sidebar.toggle')}</span>
	</IconButton>
