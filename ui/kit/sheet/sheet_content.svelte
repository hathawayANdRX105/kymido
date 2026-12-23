<script lang="ts" module>
	export type Side = "top" | "right" | "bottom" | "left";
</script>

<script lang="ts">
	import { Dialog as SheetPrimitive } from "bits-ui";
	import { ActionIcon } from '$ui/icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { cn, type WithoutChildrenOrChild } from "$helper/utils.js"
	import SheetOverlay from "./sheet_overlay.svelte";
	import SheetPortal from "./sheet_portal.svelte";
	import type { Snippet } from "svelte";
	import type { ComponentProps } from "svelte";

	let {
		ref = $bindable(null),
		class: className,
		side = "right",
		showCloseButton = true,
		/** 底部抽屉的顶部小白条（grabber）；bottom 侧默认显示。 */
		grabber = true,
		/** 底部抽屉的固定高度；默认自适应内容（max-h 70.7dvh）。 */
		bottomHeight,
		portalProps,
		children,
		...restProps
	}: WithoutChildrenOrChild<SheetPrimitive.ContentProps> & {
		side?: Side;
		showCloseButton?: boolean;
		grabber?: boolean;
		bottomHeight?: string;
		portalProps?: WithoutChildrenOrChild<ComponentProps<typeof SheetPortal>>;
		children: Snippet;
	} = $props();
</script>

<SheetPortal {...portalProps}>
	<SheetOverlay />
	<SheetPrimitive.Content
		bind:ref
		data-slot="sheet-content"
		data-side={side}
		class={cn(
			"bg-popover text-popover-foreground fixed z-50 flex flex-col gap-4 bg-clip-padding text-sm shadow-lg transition duration-200 ease-in-out data-[side=bottom]:inset-x-2 data-[side=bottom]:bottom-0 data-[side=bottom]:h-auto data-[side=bottom]:max-h-[70.7dvh] data-[side=bottom]:rounded-t-2xl data-[side=bottom]:border-x data-[side=bottom]:border-t data-[side=bottom]:border-border/70 data-[side=bottom]:pb-0 data-[side=left]:inset-y-0 data-[side=left]:left-0 data-[side=left]:h-full data-[side=left]:w-3/4 data-[side=left]:border-r data-[side=right]:inset-y-0 data-[side=right]:right-0 data-[side=right]:h-full data-[side=right]:w-3/4 data-[side=right]:border-l data-[side=top]:inset-x-0 data-[side=top]:top-0 data-[side=top]:h-auto data-[side=top]:border-b data-[side=left]:sm:max-w-sm data-[side=right]:sm:max-w-sm data-open:animate-in data-open:fade-in-0 data-[side=bottom]:data-open:slide-in-from-bottom-10 data-[side=left]:data-open:slide-in-from-left-10 data-[side=right]:data-open:slide-in-from-right-10 data-[side=top]:data-open:slide-in-from-top-10 data-closed:animate-out data-closed:fade-out-0 data-[side=bottom]:data-closed:slide-out-to-bottom-10 data-[side=left]:data-closed:slide-out-to-left-10 data-[side=right]:data-closed:slide-out-to-right-10 data-[side=top]:data-closed:slide-out-to-top-10",
			bottomHeight && side === "bottom" && `h-[${bottomHeight}]`,
			className
		)}
		{...restProps}
	>
		{@render children?.()}
		{#if showCloseButton}
			<SheetPrimitive.Close data-slot="sheet-close">
				{#snippet child({ props })}
					<IconButton class="absolute top-3 right-3" {...props} aria-label="Close">
						<ActionIcon name="x" size={16} />
					</IconButton>
				{/snippet}
			</SheetPrimitive.Close>
		{/if}
		{#if side === 'bottom' && grabber}
			<div
				data-slot="sheet-grabber"
				class="pointer-events-none absolute top-2 left-1/2 h-1 w-10 -translate-x-1/2 rounded-full bg-muted-foreground/40"
			></div>
		{/if}
	</SheetPrimitive.Content>
</SheetPortal>
