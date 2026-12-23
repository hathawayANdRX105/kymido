<script lang="ts">
	// 模型复合菜单：顶部三个 tab（模型 / 渠道 / combo）可点击也可横向拖拽切换。
	// 三个 tab 都是平铺卡片（CSS grid）；模型 tab 汇总 combo 与渠道内部模型，
	// 渠道 tab 列出真实渠道（点击打开渠道详情），combo tab 只列公开模型别名。
	import { onMount } from 'svelte'
	import { Button } from '$kit/button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { Input } from '$kit/input/index.js'
	import * as Popover from '$kit/popover/index.js'
	import * as Sheet from '$kit/sheet/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { IsMobile } from '$kit/sidebar/hooks/is_mobile.svelte.js'
	import type {
		AliasCreateRequest,
		AliasUpdateRequest,
		ChannelCreateRequest,
		ChannelDto,
		ChannelUpdateRequest,
		ThinkingLevel,
	} from '$api'
	import { harnessModelState } from './model_state.svelte.js'
	import { DEFAULT_THINKING, effectiveThinking, effortsForModel } from './view_model.js'
	import MotionSwap from '$shell/motion_swap.svelte'
	import { decideSwipeAxis } from '$shell/swipe_axis.js'
	import { MODEL_TABS, addActionForTab, resolveTabTarget, tabDragOffset, type ModelTab } from './model_tabs.js'
	import { compactBaseUrl, truncateLabel } from './channel_url.js'
	import { buildModelCards, type ModelCard } from './model_cards.js'
	import ChannelDialog from '$ui/pages/relay-channels/channel_dialog.svelte'
	import { ChannelsStore } from '$ui/pages/relay-channels/hooks.svelte.js'
	import { useDetail } from '$shell/detail.svelte.js'
	import AliasDialog from '$ui/pages/relay-aliases/alias_dialog.svelte'
	import AliasCreateDialog from '$ui/pages/relay-aliases/alias_create_dialog.svelte'
	import AliasDeleteDialog from '$ui/pages/relay-aliases/alias_delete_dialog.svelte'
	import { AliasesStore } from '$ui/pages/relay-aliases/hooks.svelte.js'
	import type { AliasRow } from '$ui/pages/relay-aliases/view_model.js'
	import EffortSlider from './effort_slider.svelte'

	// 状态：弹层开关、搜索、触发按钮引用与 tab 拖拽状态。
	let open = $state(false)
	// 详情页打开时浮层只隐藏、不丢失打开意图；返回聊天页后自动重新显示。
	function tryUseDetail() {
		try {
			return useDetail()
		} catch {
			return null
		}
	}
	const detail = tryUseDetail()
	const detailOpen = $derived(detail?.open ?? false)
	function setMenuOpen(value: boolean): void {
		if (detailOpen && !value) return
		open = value
	}
	let searching = $state(false)
	let query = $state('')
	const isMobileQuery = new IsMobile()
	const isMobile = $derived(isMobileQuery.current)
	/// 下拉菜单锚定在触发按钮上，输入框变高时位置也不会漂移。
	let triggerElement = $state<HTMLElement | null>(null)

	// tab 与横向拖拽：三页并排成一条轨道，松手后吸附到当前页或相邻页。
	let tab = $state<ModelTab>('models')
	let dragOffset = $state(0)
	let dragging = $state(false)
	let viewportElement = $state<HTMLElement | null>(null)
	/// 本次手势已锁定横向：松手后的 click 要被拦掉，避免误选模型。
	let dragMoved = false
	type TabDrag = {
		id: number
		x0: number
		y0: number
		lastX: number
		lastT: number
		velocity: number
		peak_velocity: number
		axis: 'h' | null
		baseIndex: number
		width: number
	}
	let tabDrag: TabDrag | null = null
	const tabIndex = $derived(MODEL_TABS.indexOf(tab))

	// 渠道详情：复用渠道页的 ChannelDialog 与 ChannelsStore（移动端进 DetailPane，
	// 桌面为右侧 Sheet）。数据在第一次打开渠道配置时懒加载。
	let channelDialog = $state<ReturnType<typeof ChannelDialog>>()
	const channelStore = new ChannelsStore()
	let channelStorePromise: Promise<void> | null = null
	function ensureChannelStore(): Promise<void> {
		channelStorePromise ??= channelStore.load()
		return channelStorePromise
	}

	// combo 详情：复用别名页的 AliasDialog / AliasCreateDialog / AliasDeleteDialog 与 AliasesStore。
	let aliasDialog = $state<ReturnType<typeof AliasDialog>>()
	let aliasCreateDialog = $state<ReturnType<typeof AliasCreateDialog>>()
	let aliasDeleteDialog = $state<ReturnType<typeof AliasDeleteDialog>>()
	const aliasStore = new AliasesStore()
	let aliasStorePromise: Promise<void> | null = null
	function ensureAliasStore(): Promise<void> {
		aliasStorePromise ??= aliasStore.load()
		return aliasStorePromise
	}

	/// 移动端横向居中：用视口中心作虚拟锚点，纵向仍贴住按钮。
	const menuAnchor = $derived.by(() => {
		const trigger = triggerElement
		if (!trigger || !isMobile) return trigger
		return {
			getBoundingClientRect: () => {
				const rect = trigger.getBoundingClientRect()
				return new DOMRect(window.innerWidth / 2, rect.top, 0, rect.height)
			},
		}
	})

	// 生命周期：首次挂载时确保模型数据已加载。
	onMount(() => {
		void harnessModelState.ensureLoaded()
	})

	// 卡片数据：模型 tab = combo + 渠道内部模型；combo tab = 只取 combo。
	const modelCards = $derived(
		buildModelCards(harnessModelState.channels, harnessModelState.configuredChannels),
	)
	const comboCards = $derived(modelCards.filter((card) => card.kind === 'combo'))
	const filteredCards = $derived.by(() => {
		const q = query.trim().toLowerCase()
		if (!q) return modelCards
		return modelCards.filter(
			(card) =>
				card.name.toLowerCase().includes(q) || card.subtitle.toLowerCase().includes(q),
		)
	})
	const current = $derived(harnessModelState.current)

	// 思考程度：按钮 + 悬浮步进滑轨（可选档位不含 ultra，默认 max；拖动先本地预览，松手提交）。
	let effortOpen = $state(false)
	const effortLevels = $derived(effortsForModel(current?.model.efforts ?? []))
	let effortPreview = $state<ThinkingLevel | null>(null)
	const effortLevel = $derived(
		effortPreview ?? effectiveThinking(current?.model.efforts ?? [], harnessModelState.selected.thinking),
	)

	function commitEffort(level: ThinkingLevel): void {
		effortPreview = null
		if (!current) return
		harnessModelState.select(current.channel.key, current.model.model, level)
	}

	// 点击悬浮滑轨与按钮以外的地方时收起。
	$effect(() => {
		if (!effortOpen) return
		const onPointerDown = (event: PointerEvent) => {
			const target = event.target
			if (!(target instanceof Element)) return
			if (target.closest('[data-effort-panel]') || target.closest('[data-effort-trigger]')) return
			effortOpen = false
		}
		document.addEventListener('pointerdown', onPointerDown, true)
		return () => document.removeEventListener('pointerdown', onPointerDown, true)
	})

	function isSelected(card: ModelCard): boolean {
		if (!card.source) return false
		return (
			current?.channel.key === card.source.key &&
			current?.model.model === card.source.model.model
		)
	}

	function pick(card: ModelCard): void {
		if (!card.source) return
		const { key, model } = card.source
		const efforts = effortsForModel(model.efforts)
		const thinking = isSelected(card)
			? effectiveThinking(model.efforts, harnessModelState.selected.thinking)
			: (efforts[efforts.length - 1] ?? DEFAULT_THINKING)
		harnessModelState.select(key, model.model, thinking)
	}

	// 关闭时丢弃未完成的拖拽与悬浮滑轨。
	$effect(() => {
		if (!open) {
			tabDrag = null
			dragging = false
			dragOffset = 0
			effortOpen = false
		}
	})

	// 点击输入框时收起菜单：输入框不在浮层内，聚焦即视为离开菜单。
	$effect(() => {
		if (!open) return
		const onPointerDown = (event: PointerEvent) => {
			const target = event.target
			if (!(target instanceof Element)) return
			if (target.closest('[data-slot="popover-content"]')) return
			if (target.closest('textarea, input')) open = false
		}
		document.addEventListener('pointerdown', onPointerDown, true)
		return () => document.removeEventListener('pointerdown', onPointerDown, true)
	})

	// tab 切换：点击 tab 与松手吸附都走这里。
	function selectTab(next: ModelTab): void {
		if (next === tab) return
		tab = next
		effortOpen = false
	}

	// 横向拖拽：在内容区上按下，方向锁定后跟手移动；竖向手势让给原生滚动。
	// 搜索输入框保留自己的交互，不作为拖拽起点。
	function onViewportPointerDown(event: PointerEvent): void {
		if (!event.isPrimary || event.button !== 0) {
			tabDrag = null
			return
		}
		const target = event.target as HTMLElement
		if (target.closest('input, textarea, select, [contenteditable="true"]')) return
		const width = viewportElement?.clientWidth ?? 0
		if (width === 0) return
		dragMoved = false
		tabDrag = {
			id: event.pointerId,
			x0: event.clientX,
			y0: event.clientY,
			lastX: event.clientX,
			lastT: performance.now(),
			velocity: 0,
			peak_velocity: 0,
			axis: null,
			baseIndex: tabIndex,
			width,
		}
	}

	function onViewportPointerMove(event: PointerEvent): void {
		if (!tabDrag || event.pointerId !== tabDrag.id) return
		const dx = event.clientX - tabDrag.x0
		const dy = event.clientY - tabDrag.y0
		if (!tabDrag.axis) {
			switch (decideSwipeAxis(dx, dy)) {
				case 'h': {
					tabDrag.axis = 'h'
					viewportElement?.setPointerCapture(event.pointerId)
					window.getSelection()?.removeAllRanges()
					event.preventDefault()
					dragging = true
					dragMoved = true
					break
				}
				// 竖向滚动优先，这次手势不属于 tab 切换。
				case 'v': {
					tabDrag = null
					return
				}
				default:
					return
			}
		}
		dragOffset = tabDragOffset(tabDrag.baseIndex, dx, tabDrag.width)
		const now = performance.now()
		const instant = (event.clientX - tabDrag.lastX) / Math.max(now - tabDrag.lastT, 1)
		tabDrag.velocity = tabDrag.velocity * 0.6 + instant * 0.4
		if (Math.abs(instant) > Math.abs(tabDrag.peak_velocity)) tabDrag.peak_velocity = instant
		tabDrag.lastX = event.clientX
		tabDrag.lastT = now
	}

	function finishTabDrag(event: PointerEvent, cancelled: boolean): void {
		if (!tabDrag || event.pointerId !== tabDrag.id) return
		const state = tabDrag
		tabDrag = null
		if (!state.axis) return
		if (viewportElement?.hasPointerCapture(event.pointerId)) {
			viewportElement.releasePointerCapture(event.pointerId)
		}
		dragging = false
		if (cancelled) {
			dragOffset = 0
			return
		}
		const idleMs = performance.now() - state.lastT
		const rawVelocity =
			Math.abs(state.peak_velocity) > Math.abs(state.velocity)
				? state.peak_velocity
				: state.velocity
		const targetIndex = resolveTabTarget(
			state.baseIndex,
			dragOffset,
			state.width,
			rawVelocity,
			idleMs,
		)
		dragOffset = 0
		selectTab(MODEL_TABS[targetIndex])
	}

	function onViewportClickCapture(event: MouseEvent): void {
		if (!dragMoved) return
		dragMoved = false
		event.preventDefault()
		event.stopPropagation()
	}

	// Chrome Android 会把横向拖动读成“过度滚动返回”，移动端外壳的预防
	// 只盖住舞台本身；浮层在 portal 里，要自己用非 passive 的 touchmove 拦住。
	let touchOrigin: { x: number; y: number } | null = null
	function onViewportTouchStart(event: TouchEvent): void {
		const touch = event.touches[0]
		touchOrigin = touch ? { x: touch.clientX, y: touch.clientY } : null
	}
	function onViewportTouchMove(event: TouchEvent): void {
		if (!touchOrigin || event.touches.length !== 1) return
		// 只在横向拖拽已经锁定后才拦默认行为；轻点时几像素的抖动不能 preventDefault，
		// 否则浏览器不再派发 click，卡片就点不动。
		if (tabDrag?.axis !== 'h') return
		const touch = event.touches[0]
		const dx = touch.clientX - touchOrigin.x
		const dy = touch.clientY - touchOrigin.y
		if (Math.abs(dx) > 2 && Math.abs(dx) >= Math.abs(dy)) event.preventDefault()
	}
	function onViewportTouchEnd(): void {
		touchOrigin = null
	}
	$effect(() => {
		if (!open) return
		const element = viewportElement
		if (!element) return
		element.addEventListener('touchstart', onViewportTouchStart, { passive: true })
		element.addEventListener('touchmove', onViewportTouchMove, { passive: false })
		element.addEventListener('touchend', onViewportTouchEnd, { passive: true })
		element.addEventListener('touchcancel', onViewportTouchEnd, { passive: true })
		return () => {
			element.removeEventListener('touchstart', onViewportTouchStart)
			element.removeEventListener('touchmove', onViewportTouchMove)
			element.removeEventListener('touchend', onViewportTouchEnd)
			element.removeEventListener('touchcancel', onViewportTouchEnd)
		}
	})

	// 渠道卡片：打开该渠道的详情配置；菜单保持显示，直到点其他地方自然收起。
	async function openChannel(channel: ChannelDto): Promise<void> {
		await ensureChannelStore()
		const row = channelStore.findRow(channel.key)
		if (row) channelDialog?.show(row)
	}

	// 新建渠道：tab 栏的加号在当前 tab 为「渠道」时打开渠道创建弹窗。
	async function openCreateChannel(): Promise<void> {
		await ensureChannelStore()
		channelDialog?.show(null)
	}

	// 新建 combo：别名创建弹窗；upstream 缺省用别名自身（后端要求非空）。
	async function createCombo(body: AliasCreateRequest): Promise<void> {
		await aliasStore.create({ ...body, upstream: body.upstream || body.name })
		await harnessModelState.refresh()
	}

	// tab 栏右侧的加号：不同 tab 对应不同的新建入口（模型 tab 只做聚合，没有新建）。
	const addAction = $derived.by((): { label: string; run: () => void } | null => {
		const kind = addActionForTab(tab)
		if (kind === 'channel') {
			return { label: t('harness.models.config.add_channel'), run: () => void openCreateChannel() }
		}
		if (kind === 'combo') {
			return { label: t('harness.models.config.add_combo'), run: () => aliasCreateDialog?.show() }
		}
		return null
	})

	async function saveChannel(
		key: string | null,
		body: ChannelCreateRequest | ChannelUpdateRequest,
	): Promise<void> {
		await channelStore.save(key, body)
		await harnessModelState.refresh()
	}

	// combo 卡片：打开该别名的配置详情页；菜单保持显示直到点其他地方。
	async function openCombo(card: ModelCard): Promise<void> {
		await ensureAliasStore()
		const key = card.source?.model.source_key
		const row =
			aliasStore.rows.find((entry) => entry.key === key) ??
			aliasStore.rows.find((entry) => entry.name === card.name)
		if (row) aliasDialog?.show(row)
	}

	async function saveAlias(key: string, body: AliasUpdateRequest): Promise<void> {
		await aliasStore.save(key, body)
		await harnessModelState.refresh()
	}

	async function removeAlias(row: AliasRow): Promise<void> {
		await aliasStore.remove(row.key)
		await harnessModelState.refresh()
	}

	/// 卡片通用外壳：一列两行的 grid 卡片（不用 flex），宽度随内容；内边距 4px。
	const cardClass =
		'grid w-full min-w-0 content-start gap-0.5 rounded border border-border/70 bg-background/40 p-1 text-left'
</script>

{#snippet comboMenuBody()}
			<MotionSwap token={open ? 1 : 0} preset="rise" duration={220} distance={6} class="flex flex-col">
			<!-- 顶部行：tab 栏 + 当前 tab 的操作（模型 tab：思考程度按钮；渠道/combo tab：新建加号）。 -->
			<div class="grid h-10 shrink-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-1 border-b border-border/70 px-2">
				<div class="grid grid-flow-col auto-cols-max justify-start gap-1" role="tablist" aria-label={t('harness.models.title')}>
					{#each MODEL_TABS as entry (entry)}
						<button
							type="button"
							role="tab"
							aria-selected={tab === entry}
							class="h-7 rounded-md px-3 text-xs font-medium transition-colors {tab === entry
								? 'bg-muted text-foreground'
								: 'text-muted-foreground hover:text-foreground'}"
							onclick={() => selectTab(entry)}
						>
							{t(`harness.models.tab.${entry}`)}
						</button>
					{/each}
				</div>
				{#if tab === 'models'}
					{#if current}
						<button
							type="button"
							data-effort-trigger
							class="grid h-7 grid-flow-col auto-cols-max items-center gap-1 rounded-md border border-border/70 bg-background/40 px-2 text-xs text-muted-foreground transition-colors hover:bg-accent hover:text-foreground {effortOpen
								? 'border-foreground/25 bg-accent/60 text-foreground'
								: ''}"
							aria-label={t('harness.models.effort.title')}
							title={t('harness.models.effort.title')}
							aria-expanded={effortOpen}
							onclick={() => (effortOpen = !effortOpen)}
						>
							<Icon name="brain" size={13} />
							<span>{t(`harness.models.thinking_level.${effortLevel}`)}</span>
						</button>
					{/if}
				{:else if addAction}
					<button
						type="button"
						class="grid size-7 place-items-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
						aria-label={addAction.label}
						title={addAction.label}
						onclick={addAction.run}
					>
						<Icon name="plus" size={15} />
					</button>
				{/if}
			</div>
			<!-- 悬浮步进滑轨：点击思考程度按钮展开，点击外部或切换 tab 时收起。 -->
			{#if effortOpen && tab === 'models' && current}
				<div
					class="absolute right-2 top-11 z-20 w-[16rem] rounded-lg border border-border bg-popover p-3 shadow-lg"
					data-effort-panel
				>
					<EffortSlider
						levels={effortLevels}
						value={effortLevel}
						onpreview={(level) => (effortPreview = level)}
						onchange={commitEffort}
					/>
				</div>
			{/if}
			<!-- 视口：三页并排在轨道上；横向拖动切 tab，竖向让给卡片列表滚动。 -->
			<div
				bind:this={viewportElement}
				role="presentation"
				class="relative h-[19rem] touch-pan-y overflow-hidden {dragging ? 'select-none' : ''}"
				onpointerdown={onViewportPointerDown}
				onpointermove={onViewportPointerMove}
				onpointerup={(event) => finishTabDrag(event, false)}
				onpointercancel={(event) => finishTabDrag(event, true)}
				onclickcapture={onViewportClickCapture}
			>
				<div
					class="tab-track flex h-full"
					class:tab-track-dragging={dragging}
					style:transform={`translateX(calc(${-tabIndex * 100}% + ${dragOffset}px))`}
				>
					<!-- 第一页：模型（combo + 渠道内部模型）平铺卡片。 -->
					<div
						class="grid h-full w-full shrink-0 grid-rows-[auto_minmax(0,1fr)]"
						role="tabpanel"
						aria-label={t('harness.models.tab.models')}
						inert={tab !== 'models' ? true : undefined}
					>
						<div class="px-2.5 py-2">
							{#if searching}
								<div class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2">
									<Input
										bind:value={query}
										placeholder={t('harness.models.search')}
										class="h-7 text-xs"
										wrapperClass="min-w-0"
										autofocus
										onkeydown={(event: KeyboardEvent) => {
											if (event.key !== 'Escape') return
											searching = false
											query = ''
										}}
									/>
									<button
										type="button"
										class="grid size-6 place-items-center rounded-md text-muted-foreground hover:bg-accent"
										onclick={() => {
											searching = false
											query = ''
										}}
										title={t('harness.models.config.cancel')}
										aria-label={t('harness.models.config.cancel')}
									>
										<Icon name="x" size={13} />
									</button>
								</div>
							{:else}
								<button
									type="button"
									class="grid h-7 w-full grid-cols-[auto_minmax(0,1fr)] items-center gap-2 rounded-md border border-border/70 bg-background/40 px-2 text-left text-xs text-muted-foreground hover:bg-accent/60"
									onclick={() => (searching = true)}
								>
									<Icon name="search" size={13} />
									<span class="truncate">{t('harness.models.search')}</span>
								</button>
							{/if}
						</div>
						<div class="min-h-0 touch-pan-y overflow-y-auto px-2 pb-2">
							<div class="grid grid-cols-2 gap-2">
								{#each filteredCards as card (card.id)}
									<button
										type="button"
										class="{cardClass} transition-colors hover:bg-accent/60 {isSelected(card)
											? 'border-foreground/25 bg-accent/50'
											: ''}"
										onclick={() => pick(card)}
									>
										<span class="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-1">
											<span class="truncate text-xs text-foreground">{card.name}</span>
											<span class="shrink-0 font-mono text-[0.58rem] text-muted-foreground">#{card.sourceId}</span>
										</span>
										<span class="truncate text-[0.62rem] text-muted-foreground">{card.subtitle}</span>
									</button>
								{:else}
									<p class="px-1 py-4 text-xs text-muted-foreground">{t('harness.models.empty')}</p>
								{/each}
							</div>
						</div>
					</div>

					<!-- 第二页：渠道卡片（名称 + 短地址），点击进入渠道详情。 -->
					<div
						class="h-full w-full shrink-0 touch-pan-y overflow-y-auto p-2"
						role="tabpanel"
						aria-label={t('harness.models.tab.channels')}
						inert={tab !== 'channels' ? true : undefined}
					>
						<div class="grid grid-cols-2 gap-2">
							{#each harnessModelState.configuredChannels as channel (channel.key)}
								<button
									type="button"
									class="{cardClass} transition-colors hover:bg-accent/60"
									onclick={() => void openChannel(channel)}
								>
									<span class="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-1">
										<span class="truncate text-xs font-medium text-foreground" title={channel.name}>{truncateLabel(channel.name)}</span>
										<span class="shrink-0 font-mono text-[0.58rem] text-muted-foreground">#{channel.key}</span>
									</span>
									<span class="truncate font-mono text-[0.62rem] text-muted-foreground" title={channel.base_url}>{compactBaseUrl(channel.base_url)}</span>
								</button>
							{:else}
								<p class="px-1 py-4 text-xs text-muted-foreground">{t('harness.models.channels_empty')}</p>
							{/each}
						</div>
					</div>

					<!-- 第三页：combo 卡片（只显示名称）。 -->
					<div
						class="h-full w-full shrink-0 touch-pan-y overflow-y-auto p-2"
						role="tabpanel"
						aria-label={t('harness.models.tab.combo')}
						inert={tab !== 'combo' ? true : undefined}
					>
						<div class="grid grid-cols-2 gap-2">
							{#each comboCards as card (card.id)}
								<button
									type="button"
									class="grid w-full min-w-0 content-center rounded border border-border/70 bg-background/40 p-1 text-left transition-colors hover:bg-accent/60"
									onclick={() => void openCombo(card)}
								>
									<span class="truncate text-xs text-foreground">{card.name}</span>
								</button>
							{:else}
								<p class="px-1 py-4 text-xs text-muted-foreground">{t('harness.models.empty')}</p>
							{/each}
						</div>
					</div>
				</div>
			</div>
		</MotionSwap>
{/snippet}

{#if isMobile}
	<Button
		bind:ref={triggerElement}
		variant="ghost"
		size="sm"
		class="h-7 max-w-[15rem] gap-1.5 rounded-lg px-2 text-xs font-normal text-muted-foreground hover:text-foreground"
		title={t('harness.models.title')}
		onclick={() => setMenuOpen(true)}
	>
		<span class="truncate">
			{current?.model.alias || current?.model.model || t('harness.models.title')}
		</span>
		<span
			class="shrink-0 rounded-full border border-border/60 bg-muted/40 px-1.5 py-0.5 text-[0.58rem] leading-none tracking-wide text-muted-foreground"
		>
			{t(`harness.models.thinking_level.${harnessModelState.selected.thinking}`)}
		</span>
	</Button>
	<Sheet.Root bind:open={() => open && !detailOpen, setMenuOpen}>
		<Sheet.Content side="bottom" class="gap-0 p-0">
			<Sheet.Header class="flex shrink-0 items-center justify-between border-b px-4 pb-2.5 pt-6">
				<Sheet.Title class="text-sm font-medium">{t('harness.models.title')}</Sheet.Title>
			</Sheet.Header>
			<div class="flex min-h-0 flex-1 flex-col">{@render comboMenuBody()}</div>
		</Sheet.Content>
	</Sheet.Root>
{:else}
	<Popover.Root bind:open={() => open && !detailOpen, setMenuOpen}>
		<Popover.Trigger>
			{#snippet child({ props })}
				<Button
					{...props}
					bind:ref={triggerElement}
					variant="ghost"
					size="sm"
					class="h-7 max-w-[15rem] gap-1.5 rounded-lg px-2 text-xs font-normal text-muted-foreground hover:text-foreground"
					title={t('harness.models.title')}
				>
				<span class="truncate">
					{current?.model.alias || current?.model.model || t('harness.models.title')}
				</span>
				<span
					class="shrink-0 rounded-full border border-border/60 bg-muted/40 px-1.5 py-0.5 text-[0.58rem] leading-none tracking-wide text-muted-foreground"
				>
					{t(`harness.models.thinking_level.${harnessModelState.selected.thinking}`)}
				</span>
				</Button>
			{/snippet}
		</Popover.Trigger>
		<Popover.Content side="top" align="end" sideOffset={8} collisionPadding={8} class="relative w-[27rem] max-w-[calc(100vw-2rem)] p-0">
			{@render comboMenuBody()}
		</Popover.Content>
	</Popover.Root>
{/if}

<ChannelDialog
	bind:this={channelDialog}
	headerPresets={channelStore.headerPresets}
	aliases={channelStore.aliases}
	monitors={channelStore.monitors}
	onsubmit={saveChannel}
	onprobe={(key, model) => channelStore.probe(key, model)}
	onprobedraft={(body) => channelStore.probeDraft(body)}
/>

<AliasDialog
	bind:this={aliasDialog}
	channels={aliasStore.channels}
	onsubmit={saveAlias}
	ondelete={(row) => aliasDeleteDialog?.show(row)}
/>

<AliasCreateDialog bind:this={aliasCreateDialog} onsubmit={createCombo} />

<AliasDeleteDialog bind:this={aliasDeleteDialog} onconfirm={removeAlias} />

<style>
	.tab-track {
		transition: transform 240ms cubic-bezier(0.22, 1, 0.36, 1);
		will-change: transform;
	}
	.tab-track-dragging {
		transition: none;
	}
	@media (prefers-reduced-motion: reduce) {
		.tab-track {
			transition: none;
		}
	}
</style>
