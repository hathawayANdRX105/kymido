<script lang="ts">
	// Remount only when switching views, not for each input update.
	import type { Snippet } from 'svelte'
	import { cn } from '$helper/utils.js'

	let {
		viewKey,
		children,
		class: className,
	}: {
		viewKey: string
		children: Snippet
		class?: string
	} = $props()
</script>

{#key viewKey}
	<div
		data-slot="login-panel"
		class={cn(
			'motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-2 motion-safe:duration-300',
			className,
		)}
	>
		{@render children()}
	</div>
{/key}