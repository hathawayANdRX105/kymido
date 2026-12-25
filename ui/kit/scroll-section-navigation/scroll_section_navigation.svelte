<script lang="ts">
	import { untrack } from 'svelte'
	import { MediaQuery } from 'svelte/reactivity'
	import { t } from '$i18n/index.svelte.js'
	import { Icon } from '$ui/icon/index.js'
	import * as Dock from '$kit/dock/index.js'
	import * as Dialog from '$kit/dialog/index.js'
	import * as Popover from '$kit/popover/index.js'
	import {
		activeScrollSection,
		collectScrollSections,
		resolveActiveScrollSection,
		scrollSectionTop,
		type ScrollSectionTarget,
	} from './scroll_section_navigation.js'

	let {
		viewport,
		sectionSelector = '[data-scroll-section]',
		offset = 16,
		enabled = true,
		placement,
	}: {
		viewport: HTMLElement | null
		sectionSelector?: string
		offset?: number
		enabled?: boolean
		placement: 'rail' | 'dock' | 'map'
	} = $props()

	const isMobile = new MediaQuery('(max-width: 767px)')
	const visiblePlacement = $derived(
		enabled &&
			(placement === 'map' || (placement === 'dock' ? isMobile.current : !isMobile.current)),
	)

	let targets = $state.raw<ScrollSectionTarget[]>([])
	let activeId = $state<string | null>(null)
	let canScroll = $state(false)
	let openSectionId = $state<string | null>(null)
	let selectedId = $state<string | null>(null)
	let hoveredId = $state<string | null>(null)
	let scrollActiveId = $state<string | null>(null)
	let dockOpen = $state(false)
	let railHost = $state<HTMLDivElement | null>(null)
	let railInset = $state(0)
	let mapOpen = $state(false)
	const mapBoundary = $derived(
		viewport?.closest<HTMLElement>(
			'[data-slot="sheet-content"], [data-slot="detail-pane"], [data-slot="drawer-content"], [data-slot="dialog-content"]',
		) ?? null,
	)
	const mapColumns = $derived(Math.ceil(Math.sqrt(targets.length)))

	$effect(() => {
		const root = viewport
		if (!root || !visiblePlacement) {
			for (const section of untrack(() => targets)) {
				section.element.setAttribute('data-scroll-section-active', 'false')
			}
			targets = []
			activeId = null
			canScroll = false
			scrollActiveId = null
			return
		}

		void railHost
		let frame = 0
		let observedSections = new Set<HTMLElement>()
		const resize = new ResizeObserver(schedule)
		const mutation = new MutationObserver(schedule)

		const updateTargets = () => {
			const nextTargets = collectScrollSections(root, sectionSelector)
			const nextSections = new Set(nextTargets.map(({ element }) => element))
			for (const section of observedSections) {
				if (!nextSections.has(section)) resize.unobserve(section)
			}
			for (const section of nextSections) {
				if (!observedSections.has(section)) resize.observe(section)
			}
			observedSections = nextSections
			targets = nextTargets
			canScroll = root.scrollHeight - root.clientHeight > 2
			scrollActiveId = activeScrollSection(root, nextTargets, offset)
			if (
				untrack(() => selectedId) &&
				!nextTargets.some(({ id }) => id === untrack(() => selectedId))
			) {
				selectedId = null
			}
			if (
				untrack(() => hoveredId) &&
				!nextTargets.some(({ id }) => id === untrack(() => hoveredId))
			) {
				hoveredId = null
			}
			syncActiveMarker(
				nextTargets,
				resolveActiveScrollSection(
					nextTargets,
					untrack(() => selectedId),
					untrack(() => hoveredId),
					scrollActiveId,
				),
			)
			measureRailInset(nextTargets)
		}

		function measureRailInset(sections: ScrollSectionTarget[]): void {
			if (placement !== 'rail' || !railHost) return
			const sectionLine = sections[0]?.element.querySelector<HTMLElement>(
				'[data-scroll-section-content]',
			)
			const containingBlock = railHost.offsetParent
			if (!sectionLine || !containingBlock) return
			const axis = sectionLine.getBoundingClientRect().left
			const parentLeft = containingBlock.getBoundingClientRect().left
			const centeredInset = axis - parentLeft - 12
			railInset = Math.max(-1, centeredInset)
		}

		function measure(): void {
			frame = 0
			updateTargets()
		}

		function schedule(): void {
			if (!frame) frame = requestAnimationFrame(measure)
		}

		resize.observe(root)
		mutation.observe(root, {
			childList: true,
			subtree: true,
			characterData: true,
			attributes: true,
			attributeFilter: ['id', 'hidden', 'data-scroll-section', 'data-scroll-section-title'],
		})
		root.addEventListener('scroll', schedule, { passive: true })
		root.addEventListener('wheel', clearSelectedSection, { passive: true })
		root.addEventListener('touchstart', clearSelectedSection, { passive: true })
		root.addEventListener('keydown', handleScrollKeydown)
		root.addEventListener('pointerover', handleContentPointerOver)
		root.addEventListener('pointerout', handleContentPointerOut)
		window.addEventListener('resize', schedule)
		measure()

		return () => {
			cancelAnimationFrame(frame)
			resize.disconnect()
			mutation.disconnect()
			root.removeEventListener('scroll', schedule)
			root.removeEventListener('wheel', clearSelectedSection)
			root.removeEventListener('touchstart', clearSelectedSection)
			root.removeEventListener('keydown', handleScrollKeydown)
			root.removeEventListener('pointerover', handleContentPointerOver)
			root.removeEventListener('pointerout', handleContentPointerOut)
			window.removeEventListener('resize', schedule)
		}
	})

	$effect(() => {
		if (openSectionId && !targets.some(({ id }) => id === openSectionId)) {
			openSectionId = null
		}
	})

	function handleMapOpenChange(nextOpen: boolean): void {
		mapOpen = nextOpen && mapBoundary !== null
	}

	function scrollToSection(section: ScrollSectionTarget): void {
		if (!viewport) return
		viewport.scrollTo({
			top: scrollSectionTop(viewport, section.element, offset),
			behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
		})
	}

	function showSection(section: ScrollSectionTarget): void {
		selectedId = section.id
		hoveredId = section.id
		openSectionId = section.id
		syncActiveMarker(targets, section.id)
		scrollToSection(section)
	}

	function selectDockSection(section: ScrollSectionTarget): void {
		selectedId = section.id
		hoveredId = null
		syncActiveMarker(targets, section.id)
		scrollToSection(section)
		dockOpen = false
	}

	function handlePopoverOpenChange(id: string, nextOpen: boolean): void {
		const section = targets.find((target) => target.id === id)
		if (nextOpen) {
			openSectionId = id
			if (section && !selectedId) {
				hoveredId = section.id
				syncActiveMarker(targets, section.id)
			}
			return
		}
		if (openSectionId === id) openSectionId = null
		if (section && hoveredId === section.id) {
			hoveredId = null
			syncActiveMarker(targets, selectedId ?? scrollActiveId)
		}
	}

	function syncActiveMarker(sections: readonly ScrollSectionTarget[], nextId: string | null): void {
		for (const section of sections) {
			const nextValue = String(section.id === nextId)
			if (section.element.getAttribute('data-scroll-section-active') !== nextValue) {
				section.element.setAttribute('data-scroll-section-active', nextValue)
			}
		}
		activeId = nextId
	}

	function clearSelectedSection(): void {
		if (!selectedId && !hoveredId) return
		selectedId = null
		hoveredId = null
		openSectionId = null
		syncActiveMarker(targets, scrollActiveId)
	}

	function handleScrollKeydown(event: KeyboardEvent): void {
		if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'PageUp', 'PageDown', 'Home', 'End', ' '].includes(event.key)) {
			clearSelectedSection()
		}
	}

	function handleContentPointerOver(event: PointerEvent): void {
		if (event.pointerType !== 'mouse' || !(event.target instanceof Element)) return
		const element = event.target.closest<HTMLElement>(sectionSelector)
		const section = targets.find((target) => target.element === element)
		if (!section || selectedId || hoveredId === section.id) return
		hoveredId = section.id
		syncActiveMarker(targets, section.id)
	}

	function handleContentPointerOut(event: PointerEvent): void {
		if (event.pointerType !== 'mouse' || !(event.target instanceof Element)) return
		const element = event.target.closest<HTMLElement>(sectionSelector)
		const related = event.relatedTarget instanceof Element
			? event.relatedTarget.closest<HTMLElement>(sectionSelector)
			: null
		const section = targets.find((target) => target.element === element)
		if (!section || related === element || selectedId || hoveredId !== section.id) return
		hoveredId = null
		syncActiveMarker(targets, scrollActiveId)
	}
</script>

{#if visiblePlacement && targets.length > 0 && (placement === 'map' || canScroll)}
	{#if placement === 'rail'}
		<div class="scroll-section-rail-layer" bind:this={railHost} style:inset-inline-start={`${railInset}px`}>
			<div class="scroll-section-rail-surface" data-testid="scroll-section-rail">
				{#each targets as section (section.id)}
					<Popover.Root
							open={openSectionId === section.id}
							onOpenChange={(nextOpen) => handlePopoverOpenChange(section.id, nextOpen)}
					>
						<Popover.Trigger
							type="button"
							class="scroll-section-rail-trigger"
							openOnHover
							openDelay={0}
							closeDelay={160}
							aria-haspopup="dialog"
							aria-expanded={openSectionId === section.id}
							aria-label={section.title}
							aria-current={activeId === section.id ? 'location' : undefined}
							onpointerenter={() => {
								if (!selectedId) {
									hoveredId = section.id
									syncActiveMarker(targets, section.id)
								}
							}}
							onfocus={() => {
								if (!selectedId) {
									hoveredId = section.id
									syncActiveMarker(targets, section.id)
								}
							}}
							onblur={() => {
								if (hoveredId === section.id) {
									hoveredId = null
									syncActiveMarker(targets, selectedId ?? scrollActiveId)
								}
							}}
							onclick={(event) => {
								event.preventDefault()
								showSection(section)
							}}
						>
							<span
								class="scroll-section-rail-dot"
								class:scroll-section-rail-dot-active={activeId === section.id}
							></span>
							<span class="sr-only">{section.title}</span>
						</Popover.Trigger>
						<Popover.Content
							side="right"
							align="center"
							sideOffset={10}
							class="w-56 max-w-[calc(100vw-3rem)] p-3"
						>
							<span class="truncate text-sm font-medium text-foreground">{section.title}</span>
						</Popover.Content>
					</Popover.Root>
				{/each}
			</div>
		</div>
	{:else if placement === 'dock'}
		<Dock.Slot dockKey="control:scroll-sections">
			<Popover.Root bind:open={dockOpen}>
				<Popover.Trigger
					type="button"
					class="scroll-section-dock-trigger"
					aria-label={t('common.scroll_navigation')}
					data-testid="dock-scroll-sections"
				>
					<Icon name="layers" size={18} />
				</Popover.Trigger>
				<Popover.Content side="top" align="center" sideOffset={12} class="w-64 max-w-[calc(100vw-2rem)] p-2">
					<div class="flex max-h-[min(50vh,20rem)] flex-col gap-1 overflow-y-auto overscroll-contain">
						{#each targets as section (section.id)}
							<button
								type="button"
								class="flex min-h-11 items-center gap-3 rounded-md px-3 text-left transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
								aria-label={section.title}
								aria-current={activeId === section.id ? 'location' : undefined}
								onclick={() => selectDockSection(section)}
							>
								<span class="min-w-0 truncate text-sm">{section.title}</span>
							</button>
						{/each}
					</div>
				</Popover.Content>
			</Popover.Root>
		</Dock.Slot>
	{:else}
		<Dialog.Root bind:open={() => mapOpen, handleMapOpenChange}>
			<Dialog.Trigger
				type="button"
				class="section-map-trigger"
				aria-label={t('common.scroll_navigation')}
				data-testid="section-map-trigger"
			>
				<Icon name="route" size={16} />
			</Dialog.Trigger>
			<Dialog.Content
				showCloseButton={false}
				portalProps={{ to: mapBoundary ?? undefined }}
				overlayClass="!absolute !inset-0 !z-[60] !bg-background/65 supports-backdrop-filter:!backdrop-blur-sm"
				class="!absolute !left-1/2 !top-1/2 !z-[61] !w-96 !max-w-[calc(100%_-_2rem)] !max-h-[calc(100%_-_2rem)] !-translate-x-1/2 !-translate-y-1/2 !gap-0 !overflow-y-auto !rounded-none !border-0 !bg-transparent !p-0 !shadow-none"
				onEscapeKeydown={(event) => {
					event.preventDefault()
					mapOpen = false
				}}
			>
				<Dialog.Title class="sr-only">{t('common.scroll_navigation')}</Dialog.Title>
				<div
					class="section-map-panel gap-3"
					style:grid-template-columns={`repeat(${mapColumns}, minmax(0, 1fr))`}
					data-testid="section-map"
				>
					{#each targets as section, index (section.id)}
						<button
							class="section-map-tile p-3"
							data-active={activeId === section.id}
							type="button"
							aria-label={section.title}
							aria-current={activeId === section.id ? 'location' : undefined}
							onclick={() => {
								showSection(section)
								mapOpen = false
							}}
						>
							<span class="font-mono text-xs leading-4 text-muted-foreground" aria-hidden="true">
								{String(index + 1).padStart(2, '0')}
							</span>
							<span class="w-full truncate text-sm font-medium text-foreground">{section.title}</span>
						</button>
					{/each}
				</div>
			</Dialog.Content>
		</Dialog.Root>
	{/if}
{/if}

<style>
	:global(.section-map-trigger) {
		display: inline-flex;
		width: 2rem;
		height: 2rem;
		flex: none;
		align-items: center;
		justify-content: center;
		border-radius: var(--radius);
		color: var(--muted-foreground);
		transition:
			background-color 150ms ease,
			color 150ms ease;
	}
	:global(.section-map-trigger:hover) {
		background: var(--muted);
		color: var(--foreground);
	}
	:global(.section-map-trigger:focus-visible) {
		outline: 2px solid var(--ring);
		outline-offset: 2px;
	}
	.section-map-panel {
		display: grid;
	}
	.section-map-tile {
		display: flex;
		min-width: 0;
		aspect-ratio: 1.7;
		flex-direction: column;
		align-items: flex-start;
		justify-content: space-between;
		border: 1px solid var(--border);
		border-radius: var(--radius);
		background: var(--card);
		text-align: start;
		transition:
			border-color 150ms ease,
			background-color 150ms ease;
	}
	.section-map-tile[data-active='true'] {
		border-color: var(--border-section-map-active);
	}
	.section-map-panel:has(.section-map-tile:hover) .section-map-tile[data-active='true']:not(:hover) {
		border-color: var(--border);
	}
	.section-map-tile:hover {
		border-color: var(--border-section-map-active);
		background: var(--muted);
	}
	.section-map-tile:focus-visible {
		outline: 2px solid var(--ring);
		outline-offset: 2px;
	}
	.scroll-section-rail-layer {
		position: absolute;
		z-index: 45;
		bottom: 1rem;
	}
	.scroll-section-rail-surface {
		display: flex;
		width: 1.5rem;
		flex-direction: column;
		align-items: center;
		gap: 0.25rem;
		border: 1px solid var(--border);
		border-radius: 9999px;
		background: color-mix(in oklch, var(--background) 88%, transparent);
		padding: 0.125rem;
		opacity: 0.82;
		box-shadow: var(--shadow-lg);
		backdrop-filter: blur(12px);
		transition: opacity 150ms ease;
	}
	.scroll-section-rail-layer:hover .scroll-section-rail-surface,
	.scroll-section-rail-layer:focus-within .scroll-section-rail-surface {
		opacity: 1;
	}
	:global(.scroll-section-rail-trigger) {
		display: flex;
		width: 1.25rem;
		height: 1.25rem;
		flex: none;
		align-items: center;
		justify-content: center;
		border-radius: 9999px;
		outline: none;
	}
	:global(.scroll-section-rail-trigger:focus-visible) {
		box-shadow: 0 0 0 2px var(--ring);
	}
	:global(.scroll-section-rail-trigger:hover) .scroll-section-rail-dot {
		background: var(--foreground);
	}
	.scroll-section-rail-dot {
		width: 0.5rem;
		height: 0.5rem;
		flex: none;
		border-radius: 9999px;
		background: var(--muted-foreground);
		transition:
			background-color 120ms ease,
			transform 120ms ease;
	}
	.scroll-section-rail-dot-active {
		transform: scale(1.25);
		background: var(--foreground);
	}
	:global(.scroll-section-dock-trigger) {
		display: inline-flex;
		width: 2.25rem;
		height: 2.25rem;
		align-items: center;
		justify-content: center;
		border-radius: 9999px;
		color: var(--muted-foreground);
		outline: none;
		transition:
			background-color 150ms ease,
			color 150ms ease;
	}
	:global(.scroll-section-dock-trigger:hover) {
		background: var(--muted);
		color: var(--foreground);
	}
	:global(.scroll-section-dock-trigger:focus-visible) {
		box-shadow: 0 0 0 2px var(--ring);
	}
	@media (prefers-reduced-motion: reduce) {
		.scroll-section-rail-surface,
		.scroll-section-rail-dot,
		:global(.scroll-section-dock-trigger) {
			transition: none;
		}
	}
</style>
