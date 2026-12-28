<script lang="ts" module>
	export type DrawerSide = 'bottom' | 'right'

	/** 底部抽屉的统一高度；各抽屉可传自己的 `height` 覆盖。 */
	export const DRAWER_BOTTOM_HEIGHT = '85.35dvh'
	/** 底部抽屉入场动效的过冲顶点时刻（ms）：抽屉滑到位并轻微过冲后小顿回稳，
	 * 触觉/震动反馈可挂在这个时刻附近；整体动效 420ms。 */
	export const DRAWER_SETTLE_MS = 300
</script>

<script lang="ts">
	import { Dialog as DrawerPrimitive } from 'bits-ui'
	import { ActionIcon } from '$ui/icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { cn, type WithoutChildrenOrChild } from '$helper/utils.js'
	import DrawerOverlay from './drawer_overlay.svelte'
	import DrawerPortal from './drawer_portal.svelte'
	import type { ComponentProps, Snippet } from 'svelte'

	let {
		ref = $bindable(null),
		class: className,
		side = 'bottom',
		showCloseButton = false,
		/** 底部抽屉的固定高度；不传则按内容自适应（max-h 85.35dvh）。 */
		height,
		portalProps,
		children,
		...restProps
	}: WithoutChildrenOrChild<DrawerPrimitive.ContentProps> & {
		side?: DrawerSide
		showCloseButton?: boolean
		height?: string
		portalProps?: WithoutChildrenOrChild<ComponentProps<typeof DrawerPortal>>
		children: Snippet
	} = $props()
</script>

<!-- 定高走内联样式：动态插值类 h-[${height}] JIT 不会生成，
     且会被基串 data-[side=bottom]:h-auto 的更高特异性覆盖。 -->
<DrawerPortal {...portalProps}>
	<DrawerOverlay />
	<DrawerPrimitive.Content
		bind:ref
		data-slot="drawer-content"
		data-side={side}
		class={cn(
			'bg-popover text-popover-foreground fixed z-50 flex flex-col gap-4 bg-clip-padding text-sm shadow-lg transition duration-200 ease-in-out data-[side=bottom]:inset-x-2 data-[side=bottom]:bottom-0 data-[side=bottom]:h-auto data-[side=bottom]:max-h-[85.35dvh] data-[side=bottom]:rounded-t-2xl data-[side=bottom]:border-x data-[side=bottom]:border-t data-[side=bottom]:border-border/70 data-[side=bottom]:pb-0 data-[side=right]:inset-y-0 data-[side=right]:right-0 data-[side=right]:h-full data-[side=right]:w-3/4 data-[side=right]:border-l data-[side=right]:sm:max-w-sm data-open:animate-in data-open:fade-in-0 data-[side=right]:data-open:slide-in-from-right-10 data-closed:animate-out data-closed:fade-out-0 data-[side=bottom]:data-closed:slide-out-to-bottom-10 data-[side=right]:data-closed:slide-out-to-right-10',
			className,
		)}
		style={height && side === 'bottom' ? `height: ${height}` : undefined}
		{...restProps}
	>
		{@render children?.()}
		{#if showCloseButton}
			<DrawerPrimitive.Close data-slot="drawer-close-button">
				{#snippet child({ props })}
					<IconButton class="absolute top-3 right-3" {...props} aria-label="Close">
						<ActionIcon name="x" size={16} />
					</IconButton>
				{/snippet}
			</DrawerPrimitive.Close>
		{/if}
	</DrawerPrimitive.Content>
</DrawerPortal>

<style>
	/* 底部抽屉入场：缓出上滑，末端小顿——先轻微过冲（72% 处，约 DRAWER_SETTLE_MS）
	 * 再回稳，给触觉/震动反馈一个明确的时间锚点。覆盖 tw 的通用 slide-in：
	 * 淡入并入同一段关键帧，避免两套 animation 互相覆盖。 */
	@keyframes drawer-bottom-settle {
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
	:global([data-slot='drawer-content'][data-side='bottom'][data-state='open']) {
		animation: drawer-bottom-settle 420ms cubic-bezier(0.22, 1, 0.36, 1) both;
	}
	/* 关闭位移动画：整体下滑出屏（覆盖 tw 的 fade-out + slide-out-to-bottom-10，
	 * 那个只移 2.5rem，看不出滑动感）。 */
	@keyframes drawer-bottom-leave {
		from {
			transform: translateY(0);
			opacity: 1;
		}
		to {
			transform: translateY(100%);
			opacity: 0.6;
		}
	}
	:global([data-slot='drawer-content'][data-side='bottom'][data-state='closed']) {
		animation: drawer-bottom-leave 240ms cubic-bezier(0.4, 0, 1, 1) both;
	}
	@media (prefers-reduced-motion: reduce) {
		:global([data-slot='drawer-content'][data-side='bottom'][data-state='open']),
		:global([data-slot='drawer-content'][data-side='bottom'][data-state='closed']) {
			animation-duration: 1ms;
		}
	}
</style>
