<script lang="ts" module>
	export type Side = "top" | "right" | "bottom" | "left";

	/** 底部抽屉的统一高度；各抽屉可传自己的 `bottomHeight` 覆盖。 */
	export const SHEET_BOTTOM_HEIGHT = "70.7dvh";
	/** 底部抽屉入场动效的过冲顶点时刻（ms）：抽屉滑到位并轻微过冲后小顿回稳，
	 * 触觉/震动反馈可挂在这个时刻附近；整体动效 420ms。 */
	export const SHEET_SETTLE_MS = 300;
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
		/** 把手下拉超过阈值时调用（由 Sheet.Root 受控 open 关闭）。 */
		close,
		portalProps,
		children,
		...restProps
	}: WithoutChildrenOrChild<SheetPrimitive.ContentProps> & {
		side?: Side;
		showCloseButton?: boolean;
		grabber?: boolean;
		bottomHeight?: string;
		close?: () => void;
		portalProps?: WithoutChildrenOrChild<ComponentProps<typeof SheetPortal>>;
		children: Snippet;
	} = $props();
</script>

<!-- 定高走内联样式：动态插值类 h-[${bottomHeight}] JIT 不会生成，
     且会被基串 data-[side=bottom]:h-auto 的更高特异性覆盖。 -->
<SheetPortal {...portalProps}>
	<SheetOverlay />
	<SheetPrimitive.Content
		bind:ref
		data-slot="sheet-content"
		data-side={side}
		class={cn(
			"bg-popover text-popover-foreground fixed z-50 flex flex-col gap-4 bg-clip-padding text-sm shadow-lg transition duration-200 ease-in-out data-[side=bottom]:inset-x-2 data-[side=bottom]:bottom-0 data-[side=bottom]:h-auto data-[side=bottom]:max-h-[70.7dvh] data-[side=bottom]:rounded-t-2xl data-[side=bottom]:border-x data-[side=bottom]:border-t data-[side=bottom]:border-border/70 data-[side=bottom]:pb-0 data-[side=left]:inset-y-0 data-[side=left]:left-0 data-[side=left]:h-full data-[side=left]:w-3/4 data-[side=left]:border-r data-[side=right]:inset-y-0 data-[side=right]:right-0 data-[side=right]:h-full data-[side=right]:w-3/4 data-[side=right]:border-l data-[side=top]:inset-x-0 data-[side=top]:top-0 data-[side=top]:h-auto data-[side=top]:border-b data-[side=left]:sm:max-w-sm data-[side=right]:sm:max-w-sm data-open:animate-in data-open:fade-in-0 data-[side=left]:data-open:slide-in-from-left-10 data-[side=right]:data-open:slide-in-from-right-10 data-[side=top]:data-open:slide-in-from-top-10 data-closed:animate-out data-closed:fade-out-0 data-[side=bottom]:data-closed:slide-out-to-bottom-10 data-[side=left]:data-closed:slide-out-to-left-10 data-[side=right]:data-closed:slide-out-to-right-10 data-[side=top]:data-closed:slide-out-to-top-10",
			className
		)}
		style={bottomHeight && side === "bottom" ? `height: ${bottomHeight}` : undefined}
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
			<!-- 把手可下拉关闭：无关闭钮的纯触屏场景靠它关抽屉；阈值一半即收。 -->
			<div
				data-slot="sheet-grabber"
				class="absolute top-0 left-1/0 flex h-6 w-full touch-none items-start justify-center pt-2"
				role="button"
				tabindex="-1"
				aria-label="Close"
				onpointerdown={(event) => {
					const bar = event.currentTarget
					const startY = event.clientY
					let lastY = startY
					const onMove = (move: PointerEvent) => {
						lastY = move.clientY
						bar.style.transform = `translateY(${Math.max(0, lastY - startY)}px)`
					}
					const onUp = () => {
						window.removeEventListener('pointermove', onMove)
						window.removeEventListener('pointerup', onUp)
						if (lastY - startY > 40) close?.()
						bar.style.transform = ''
					}
					window.addEventListener('pointermove', onMove)
					window.addEventListener('pointerup', onUp)
				}}
			>
				<div class="h-1 w-10 rounded-full bg-muted-foreground/40"></div>
			</div>
		{/if}
	</SheetPrimitive.Content>
</SheetPortal>

<style>
	/* 底部抽屉入场：缓出上滑，末端小顿——先轻微过冲（72% 处，约 SHEET_SETTLE_MS）
	 * 再回稳，给触觉/震动反馈一个明确的时间锚点。覆盖 tw 的通用 slide-in：
	 * 淡入并入同一段关键帧，避免两套 animation 互相覆盖。 */
	@keyframes sheet-bottom-settle {
		0% {
			transform: translateY(100%);
			opacity: 0;
		}
		45% {
			opacity: 1;
		}
		72% {
			transform: translateY(-1.25%);
			opacity: 1;
		}
		87% {
			transform: translateY(0.4%);
		}
		100% {
			transform: translateY(0);
			opacity: 1;
		}
	}
	:global([data-slot='sheet-content'][data-side='bottom'][data-state='open']) {
		animation: sheet-bottom-settle 420ms cubic-bezier(0.22, 1, 0.36, 1) both;
	}
	@media (prefers-reduced-motion: reduce) {
		:global([data-slot='sheet-content'][data-side='bottom'][data-state='open']) {
			animation-duration: 1ms;
		}
	}
</style>
