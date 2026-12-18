<script lang="ts">
	// FormDialog —— 创建/编辑/确认表单的统一外壳：
	// - 桌面端：右侧 Sheet 抽屉（无 footer、无描述、操作图标按钮在 header 右侧、
	//   editor 变体正文零内边距以贴合 FormPanel 线条）；
	// - 移动端（< 768px）：不弹 Sheet，直接把内容与操作放进右侧 DetailPane。
	import * as Sheet from '$kit/sheet/index.js'
	import { IsMobile } from '$kit/sidebar/hooks/is_mobile.svelte.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { ScrollSectionNavigation } from '$kit/scroll-section-navigation/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { cn } from '$helper/utils.js'
	import { useDetail } from '$shell/detail.svelte.js'
	import type { PageAction } from '$shell/page_actions.svelte.js'
	import { getContext, onDestroy, type Snippet } from 'svelte'

	let {
		open = $bindable(false),
		title,
		submitLabel,
		cancelLabel: _cancelLabel,
		busy = false,
		hideCancel = false,
		submitVariant = 'default',
		size = 'md',
		variant = 'standard',
		draggable: _draggable = false,
		class: className,
		onsubmit,
		oncancel,
		headerActions,
		children,
	}: {
		open?: boolean
		title: string
		submitLabel?: string
		cancelLabel?: string
		busy?: boolean
		hideCancel?: boolean
		submitVariant?: 'default' | 'destructive'
		size?: 'md' | 'lg' | 'xl'
		variant?: 'standard' | 'editor'
		draggable?: boolean
		class?: string
		onsubmit: () => void
		oncancel: () => void
		headerActions?: Snippet
		children: Snippet
	} = $props()

	const saveText = $derived(submitLabel ?? t('relay.common.save'))
	const closeText = $derived(t('relay.common.close'))
	const submitIcon = $derived(
		submitVariant === 'destructive' ? 'trash-2' : hideCancel ? 'check' : 'save',
	)

	const isMobileQuery = new IsMobile()
	const isMobile = $derived(isMobileQuery.current)

	// 仅在 ConsoleShell 提供的 DetailState 上下文存在时启用移动端 right pane 路由；
	// 独立单测或无 shell 场景安全回退为 null。
	function tryUseDetail() {
		try {
			return useDetail()
		} catch {
			return null
		}
	}
	const detail = tryUseDetail()
	const useMobilePane = $derived(isMobile && detail !== null)

	const detailId = $props.id()
	let bodyRef = $state<HTMLDivElement | null>(null)
	let pushedToDetail = $state(false)
	let mainPaneBounds = $state<{ left: number; width: number } | null>(null)

	$effect(() => {
		const dialogOpen = open
		if (isMobile) {
			mainPaneBounds = null
			return
		}
		const pane = document.querySelector<HTMLElement>('.app-shell .pane-face:not([inert])')
		if (!pane) return
		let frame = 0
		const updateBounds = () => {
			const rect = pane.getBoundingClientRect()
			mainPaneBounds = { left: rect.left, width: rect.width }
		}
		const scheduleBounds = () => {
			cancelAnimationFrame(frame)
			frame = requestAnimationFrame(updateBounds)
		}
		const resize = new ResizeObserver(scheduleBounds)
		resize.observe(pane)
		resize.observe(document.body)
		window.addEventListener('resize', scheduleBounds)
		updateBounds()
		if (dialogOpen) scheduleBounds()
		return () => {
			cancelAnimationFrame(frame)
			resize.disconnect()
			window.removeEventListener('resize', scheduleBounds)
		}
	})

	function handleOpenChange(next: boolean): void {
		if (next === open) return
		open = next
		if (!next) oncancel()
	}

	function handleOpenAutoFocus(event: Event): void {
		event.preventDefault()
	}

	// 每次打开重置滚动位置。
	$effect(() => {
		if (!open) return
		if (bodyRef) bodyRef.scrollTop = 0
	})

	// 移动端：把表单内容与操作同步到右侧 DetailPane，并在关闭/卸载时同步状态。
	$effect(() => {
		if (!useMobilePane || !detail) {
			if (pushedToDetail && detail?.view?.id === detailId) {
				detail.close()
			}
			pushedToDetail = false
			return
		}
		if (open) {
			const actions: PageAction[] = [
				{
					id: `${detailId}-submit`,
					label: busy ? t('relay.common.processing') : saveText,
					icon: submitIcon,
					disabled: busy,
					onSelect: onsubmit,
				},
			]
			detail.show({
				id: detailId,
				title,
				content: mobileBody,
				actions,
				flushBody: variant === 'editor',
				sectionNavigation: true,
			})
			pushedToDetail = true
		} else if (pushedToDetail) {
			if (detail.view?.id === detailId) detail.close()
			pushedToDetail = false
		}
	})

	// 用户在移动端通过 DetailPane 关闭按钮或右滑手势收起面板时，同步关闭 open。
	$effect(() => {
		if (!useMobilePane || !detail || !pushedToDetail) return
		if (!detail.open && open) {
			pushedToDetail = false
			open = false
			oncancel()
		}
	})

	onDestroy(() => {
		if (pushedToDetail && detail?.view?.id === detailId) {
			detail.close()
		}
	})

	// 保留 getContext 引用避免未使用警告（useDetail 内部使用）。
	void getContext
</script>

{#snippet mobileBody()}
	{#if headerActions}
		<div class="flex items-center justify-end gap-1 border-b px-4 py-2">
			{@render headerActions()}
		</div>
	{/if}
	<div class={cn(variant === 'editor' ? 'dialog-editor-content pt-4' : '')}>
		{@render children()}
	</div>
{/snippet}

{#if !useMobilePane}
	<Sheet.Root bind:open={() => open, handleOpenChange}>
		<Sheet.Content
			side="right"
			showCloseButton={false}
			onOpenAutoFocus={handleOpenAutoFocus}
			class={cn(
				'form-dialog-main-pane-sheet flex w-full flex-col gap-0 p-0 sm:w-full',
				mainPaneBounds
					? 'sm:!max-w-none'
					: size === 'xl'
						? 'sm:!w-[calc(100vw-19.5625rem)] sm:!max-w-[calc(100vw-19.5625rem)]'
						: size === 'lg'
							? 'sm:!max-w-2xl'
							: 'sm:!max-w-lg',
				className,
			)}
			style={mainPaneBounds ? `left:${mainPaneBounds.left}px;right:auto;width:${mainPaneBounds.width}px` : undefined}
		>
			<Sheet.Header class="flex shrink-0 flex-col gap-2 border-b px-4 py-3">
				<div class="flex w-full items-center justify-between gap-3">
					<Sheet.Title class="min-w-0 truncate text-sm font-medium">{title}</Sheet.Title>
					<div class="flex shrink-0 items-center gap-1">
						{#if headerActions}{@render headerActions()}{/if}
						<ScrollSectionNavigation placement="map" viewport={bodyRef} enabled={open} />
						<IconButton
							onclick={onsubmit}
							disabled={busy}
							aria-label={busy ? t('relay.common.processing') : saveText}
							title={busy ? t('relay.common.processing') : saveText}
						>
							<Icon name={submitIcon} />
						</IconButton>
						<IconButton
							onclick={() => handleOpenChange(false)}
							disabled={busy}
							aria-label={closeText}
							title={closeText}
						>
							<Icon name="x" />
						</IconButton>
					</div>
				</div>
			</Sheet.Header>

			<div class="dialog-editor-scroll-host">
				<div
					bind:this={bodyRef}
					class={cn(
						'dialog-scroll min-h-0 min-w-0 flex-1 overflow-y-auto',
						variant === 'editor' ? 'p-0' : 'px-4 py-4',
					)}
				>
					<div class={cn(variant === 'editor' && 'dialog-editor-content pt-4')}>
						{@render children()}
					</div>
				</div>
			</div>
		</Sheet.Content>
	</Sheet.Root>
{/if}

<style>
	.dialog-scroll {
		scrollbar-width: thin;
		scrollbar-color: var(--line-default) transparent;
	}
	.dialog-scroll::-webkit-scrollbar {
		width: 4px;
		height: 4px;
	}
	.dialog-scroll::-webkit-scrollbar-track {
		background: transparent;
	}
	.dialog-scroll::-webkit-scrollbar-thumb {
		height: 24px;
		min-height: 24px;
		max-height: 48px;
		border-radius: 9999px;
		background-color: var(--line-default);
	}
	.dialog-editor-content {
		position: relative;
		display: flex;
		flex-direction: column;
		min-height: 100%;
	}
	.dialog-editor-scroll-host {
		position: relative;
		display: flex;
		min-height: 0;
		flex: 1 1 0%;
	}
	:global(.dialog-editor-content > [data-slot='field-group']) {
		flex: 1 0 auto;
	}
	:global(.dialog-editor-content > [data-slot='field-group'] > .form-section:last-of-type) {
		flex: 1 0 auto;
	}
</style>
