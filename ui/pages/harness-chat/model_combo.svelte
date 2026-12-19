<script lang="ts">
	// 模型复合菜单：顶部 tab 在「筛选」与「渠道」两页间横向拖拽切换。
	// 筛选页：左列渠道 rail 是导航，右列是模型列表。顶部一行显示当前渠道名并可
	// 按需展开成搜索框；每行显示上下文窗口与思考程度，选中模型可就地调整 effort。
	// 渠道页：reply 的真实渠道卡片，目前只展示名称与 Base URL。
	import { onDestroy, onMount } from 'svelte'
	import { Button } from '$kit/button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { Input } from '$kit/input/index.js'
	import * as Popover from '$kit/popover/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { IsMobile } from '$kit/sidebar/hooks/is_mobile.svelte.js'
	import type { ChannelCreateRequest, ChannelDto, ChannelUpdateRequest, HarnessModelView, ThinkingLevel } from '$api'
	import EffortSlider from './effort_slider.svelte'
	import ChannelIcon from './channel_icon.svelte'
	import { resolveChannelPreset } from './channel_icons.js'
	import { harnessModelState } from './model_state.svelte.js'
	import { contextLabel, effectiveThinking, sortEfforts } from './view_model.js'
	import MotionSwap from '$shell/motion_swap.svelte'
	import { decideSwipeAxis } from '$shell/swipe_axis.js'
	import { MODEL_TABS, resolveTabTarget, tabDragOffset, type ModelTab } from './model_tabs.js'
	import { compactBaseUrl } from './channel_url.js'
	import ChannelDialog from '$ui/pages/relay-channels/channel_dialog.svelte'
	import { ChannelsStore } from '$ui/pages/relay-channels/hooks.svelte.js'

	// 状态：弹层开关、搜索、渠道导航与列表/rail/触发按钮的 DOM 引用。
	let { onmanage }: { onmanage: () => void } = $props()
	let open = $state(false)
	let searching = $state(false)
	let query = $state('')
	const isMobileQuery = new IsMobile()
	const isMobile = $derived(isMobileQuery.current)
	/// 当前导航到的渠道；null 表示尚未选择。
	let activeChannel = $state<string | null>(null)
	let listElement = $state<HTMLElement | null>(null)
	let railElement = $state<HTMLElement | null>(null)
	/// 下拉菜单锚定在触发按钮上，输入框变高时位置也不会漂移。
	let triggerElement = $state<HTMLElement | null>(null)

	// tab 与横向拖拽：两页并排成一条轨道，松手后吸附到当前页或相邻页。
	let tab = $state<ModelTab>('filter')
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

	// effort 步进状态：当前展开的行与拖动时的实时档位。
	/// 正在调整 effort 的行（`channelKey:model`）。
	let effortTarget = $state<string | null>(null)
	/// 拖动滑轨时的实时档位：让 chip 与面板同步显示。
	let effortPreview = $state<ThinkingLevel | null>(null)


	// 生命周期：首次挂载时确保模型数据已加载。
	onMount(() => {
		void harnessModelState.ensureLoaded()
	})

	// 展示辅助：渠道短 id / 渠道名 / 思考档位文案。
	/** 渠道短 id：key 末 4 位，列表与 rail 共用同一形式。 */
	function shortId(channelKey: string): string {
		return channelKey.slice(-4)
	}

	function channelLabel(channelKey: string | null): string {
		if (!channelKey) return t('harness.models.all_channels')
		const channel = harnessModelState.channels.find((entry) => entry.key === channelKey)
		return channel ? `#${shortId(channel.key)}` : t('harness.models.all_channels')
	}

	function thinkingLabel(level: ThinkingLevel): string {
		return t(`harness.models.thinking_level.${level}`)
	}


	// 行交互：行 id、effort 面板开关与应用、搜索过滤、选中判定。
	function rowId(channelKey: string, model: string): string {
		return `${channelKey}:${model}`
	}

	function toggleEffort(channelKey: string, model: string): void {
		const id = rowId(channelKey, model)
		effortTarget = effortTarget === id ? null : id
		effortPreview = null
	}

	async function applyEffort(
		channelKey: string,
		model: string,
		level: ThinkingLevel,
	): Promise<void> {
		try {
			await harnessModelState.select(channelKey, model, level)
		} finally {
			effortPreview = null
		}
	}

	const filtered = $derived.by(() => {
		const q = query.trim().toLowerCase()
		if (!q) return harnessModelState.channels
		return harnessModelState.channels
			.map((channel) => ({
				...channel,
				models: channel.models.filter(
					(model) =>
						model.model.toLowerCase().includes(q) ||
						model.alias.toLowerCase().includes(q) ||
						channel.name.toLowerCase().includes(q) ||
						shortId(channel.key).includes(q),
				),
			}))
			.filter((channel) => channel.models.length > 0)
	})

	const current = $derived(harnessModelState.current)

	/** 行高亮以 effective current 为准：未显式选择时目录里的第一个模型就是当前模型。 */
	function isSelected(channelKey: string, model: string): boolean {
		return current?.channel.key === channelKey && current?.model.model === model
	}

	/// 步进滑轨面板的目标行：由 effortTarget 反查渠道与模型。
	const effortRow = $derived.by(() => {
		if (!effortTarget) return null
		for (const channel of harnessModelState.channels) {
			for (const model of channel.models) {
				if (rowId(channel.key, model.model) === effortTarget) {
					return { channel, model, efforts: sortEfforts(model.efforts) }
				}
			}
		}
		return null
	})

	// rail 导航与滚动同步：点击跳转、滚轮切换、滚动跟随高亮。
	/// 导航：先滚动，停稳后才高亮 rail 对应项，避免中途闪过高亮。
	let pendingNav: string | null = null
	let settleTimer = 0
	onDestroy(() => window.clearTimeout(settleTimer))
	function navigate(channelKey: string): void {
		railElement
			?.querySelector<HTMLElement>(`[data-rail-channel="${channelKey}"]`)
			?.scrollIntoView({ block: 'nearest' })
		const group = listElement?.querySelector<HTMLElement>(`[data-channel="${channelKey}"]`)
		if (!group || !listElement) {
			activeChannel = channelKey
			return
		}
		pendingNav = channelKey
		listElement.scrollTo({ top: group.offsetTop - listElement.offsetTop, behavior: 'smooth' })
	}

	// rail 上滚轮快速切换渠道：累计到一档就前进/后退一格，rail 自身不滚动。
	let wheelDelta = 0
	$effect(() => {
		const rail = railElement
		if (!rail) return
		const onWheel = (event: WheelEvent) => {
			const channels = harnessModelState.channels
			if (channels.length === 0) return
			event.preventDefault()
			wheelDelta += event.deltaY
			if (Math.abs(wheelDelta) < 40) return
			const direction = wheelDelta > 0 ? 1 : -1
			wheelDelta = 0
			const index = channels.findIndex((channel) => channel.key === (pendingNav ?? activeChannel))
			if (index < 0) {
				navigate(channels[0].key)
				return
			}
			navigate(channels[Math.min(channels.length - 1, Math.max(0, index + direction))].key)
		}
		rail.addEventListener('wheel', onWheel, { passive: false })
		return () => rail.removeEventListener('wheel', onWheel)
	})

	/// 右列滚动时 rail 跟随：高亮顶部可见渠道，并把它滚进 rail 视口。
	function syncFromScroll(): void {
		if (!listElement) return
		if (pendingNav) {
			// 平滑滚动期间保持旧高亮；停稳后再切到目标渠道。
			window.clearTimeout(settleTimer)
			settleTimer = window.setTimeout(() => {
				if (pendingNav) activeChannel = pendingNav
				pendingNav = null
			}, 140)
			return
		}
		const top = listElement.scrollTop
		let visible: string | null = null
		// 滚到底时最后一组可能刚好差几像素，直接认定它，避免高亮卡在上一组。
		const atBottom = listElement.scrollTop + listElement.clientHeight >= listElement.scrollHeight - 4
		for (const group of listElement.querySelectorAll<HTMLElement>('[data-channel]')) {
			if (atBottom || group.offsetTop - listElement.offsetTop <= top + 12) {
				visible = group.dataset.channel ?? null
			}
		}
		if (!visible || visible === activeChannel) return
		activeChannel = visible
		railElement
			?.querySelector<HTMLElement>(`[data-rail-channel="${visible}"]`)
			?.scrollIntoView({ block: 'nearest' })
	}

	// 联动效果：打开时对齐渠道、关闭时清理状态、外点/Escape 收起、选中与滚动复位。
	// 打开时把顶部渠道名对齐到当前模型所属渠道；之后由 rail 导航更新。
	let wasOpen = false
	$effect(() => {
		if (open && !wasOpen) {
			wasOpen = true
			activeChannel = current?.channel.key ?? null
		} else if (!open) {
			wasOpen = false
		}
	})

	// 关闭时收起 effort 面板并丢弃未完成的拖拽。
	$effect(() => {
		if (!open) {
			effortTarget = null
			effortPreview = null
			tabDrag = null
			dragging = false
			dragOffset = 0
		}
	})

	// effort 面板是悬浮层：点击面板与 chip 以外的位置，或按 Escape 时收起。
	$effect(() => {
		if (!effortTarget) return
		const onPointerDown = (event: PointerEvent) => {
			const target = event.target
			if (!(target instanceof Element)) return
			if (target.closest('[data-effort-panel]') || target.closest('[data-effort-chip]')) return
			effortTarget = null
			effortPreview = null
		}
		const onKeydown = (event: KeyboardEvent) => {
			if (event.key !== 'Escape') return
			event.preventDefault()
			event.stopPropagation()
			effortTarget = null
			effortPreview = null
		}
		window.addEventListener('pointerdown', onPointerDown, true)
		window.addEventListener('keydown', onKeydown, true)
		return () => {
			window.removeEventListener('pointerdown', onPointerDown, true)
			window.removeEventListener('keydown', onKeydown, true)
		}
	})

	async function pick(channel: { key: string }, model: HarnessModelView): Promise<void> {
		// 当前模型沿用已记住的档位；切到别的模型时用它支持的最高档（与行内展示一致）。
		const efforts = sortEfforts(model.efforts)
		const thinking = isSelected(channel.key, model.model)
			? effectiveThinking(efforts, harnessModelState.selected.thinking)
			: (efforts[efforts.length - 1] ?? 'off')
		effortTarget = null
		await harnessModelState.select(channel.key, model.model, thinking)
	}

	// 面板在选项下方展开：打开时滚进列表视口，避免贴边被裁掉。
	$effect(() => {
		if (!effortTarget) return
		const frame = requestAnimationFrame(() => {
			listElement?.querySelector('[data-effort-panel]')?.scrollIntoView({ block: 'nearest' })
		})
		return () => cancelAnimationFrame(frame)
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

	// tab 切换：点击 tab 与松手吸附都走这里；离开筛选页时收起 effort 面板。
	function selectTab(next: ModelTab): void {
		if (next === tab) return
		tab = next
		effortTarget = null
		effortPreview = null
	}

	// 横向拖拽：在内容区上按下，方向锁定后跟手移动；竖向手势让给原生滚动。
	// 搜索输入框、effort 面板与滑轨 chip 保留自己的交互，不作为拖拽起点。
	function onViewportPointerDown(event: PointerEvent): void {
		if (!event.isPrimary || event.button !== 0) {
			tabDrag = null
			return
		}
		const target = event.target as HTMLElement
		if (target.closest('input, textarea, select, [contenteditable="true"], [data-effort-panel], [data-effort-chip]'))
			return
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

	// 渠道卡片：收起菜单后打开该渠道的详情配置。
	async function openChannel(channel: ChannelDto): Promise<void> {
		open = false
		await ensureChannelStore()
		const row = channelStore.findRow(channel.key)
		if (row) channelDialog?.show(row)
	}

	async function saveChannel(
		key: string | null,
		body: ChannelCreateRequest | ChannelUpdateRequest,
	): Promise<void> {
		await channelStore.save(key, body)
		await harnessModelState.refresh()
	}
</script>

<Popover.Root bind:open>
	<Popover.Trigger>
<!-- 触发按钮：显示当前模型名与思考档位徽标（拖动预览档位优先）。 -->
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
					{t(`harness.models.thinking_level.${effortPreview ?? harnessModelState.selected.thinking}`)}
				</span>
			</Button>
		{/snippet}
	</Popover.Trigger>

<!-- 弹层内容：左 rail 右列表；移动端用 menuAnchor 虚拟锚点居中。 -->
	<Popover.Content side="top" align={isMobile ? 'center' : 'end'} sideOffset={8} collisionPadding={8} customAnchor={menuAnchor} class="relative w-[27rem] max-w-[calc(100vw-2rem)] p-0">
		<MotionSwap token={open ? 1 : 0} preset="rise" duration={220} distance={6} class="flex flex-col">
			<!-- tab 栏：筛选页 / 渠道页；内容区也能左右拖拽切换。 -->
			<div class="flex h-10 shrink-0 items-center gap-1 border-b border-border/70 px-2" role="tablist" aria-label={t('harness.models.title')}>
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
			<!-- 视口：两页并排在轨道上；横向拖动切 tab，竖向让给列表滚动。 -->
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
			<!-- 第一页：筛选（左 rail + 右模型列表）。 -->
			<div
				class="flex h-full w-full shrink-0"
				role="tabpanel"
				aria-label={t('harness.models.tab.filter')}
				inert={tab !== 'filter' ? true : undefined}
			>
			<!-- 第一列：渠道 rail，可滚动；点击导航到对应分组 -->
			<div bind:this={railElement} class="flex w-12 shrink-0 [scrollbar-width:none] flex-col items-center gap-1 overflow-y-auto border-r border-border/70 bg-muted/20 py-2 [&::-webkit-scrollbar]:hidden">
				{#each harnessModelState.channels as channel, index (channel.key)}
					<button
						type="button"
						data-rail-channel={channel.key}
						class="grid size-8 shrink-0 place-items-center rounded-lg {activeChannel === channel.key
							? 'bg-accent text-foreground'
							: 'text-muted-foreground hover:bg-accent/60'}"
						onclick={() => navigate(channel.key)}
						title={channel.name}
						aria-label={channel.name}
					>
						<ChannelIcon preset={resolveChannelPreset(channel.icon, index)} />
					</button>
				{/each}
				<button
					type="button"
					class="mt-auto grid size-8 shrink-0 place-items-center rounded-lg text-muted-foreground hover:bg-accent/60"
					onclick={() => {
						open = false
						onmanage()
					}}
					title={t('harness.models.manage')}
					aria-label={t('harness.models.manage')}
				>
					<Icon name="settings" size={14} />
				</button>
			</div>

			<!-- 第二列：顶部渠道名/搜索 + 可滚动模型列表 -->
			<div class="flex min-w-0 flex-1 flex-col">
			<!-- 顶部行：渠道名与搜索框互斥展开。 -->
				<div class="flex h-10 shrink-0 items-center gap-2 border-b border-border/70 px-2.5">
					{#if searching}
						<Input
							bind:value={query}
							placeholder={t('harness.models.search')}
							class="h-7 text-xs"
							wrapperClass="flex-1"
							autofocus
							onkeydown={(event: KeyboardEvent) => {
								if (event.key !== 'Escape') return
								searching = false
								query = ''
							}}
						/>
						<button
							type="button"
							class="grid size-6 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-accent"
							onclick={() => {
								searching = false
								query = ''
							}}
							title={t('harness.models.config.cancel')}
							aria-label={t('harness.models.config.cancel')}
						>
							<Icon name="x" size={13} />
						</button>
					{:else}
						<span class="min-w-0 flex-1 truncate text-[0.7rem] font-medium text-muted-foreground">
							{channelLabel(activeChannel)}
						</span>
						<button
							type="button"
							class="grid size-6 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-accent"
							onclick={() => (searching = true)}
							title={t('harness.models.search')}
							aria-label={t('harness.models.search')}
						>
							<Icon name="search" size={13} />
						</button>
					{/if}
				</div>

			<!-- 模型列表：按渠道分组，滚动时经 syncFromScroll 同步 rail 高亮。 -->
				<div bind:this={listElement} onscroll={syncFromScroll} class="relative min-h-0 flex-1 overflow-y-auto p-1.5">
					{#each filtered as channel, channelIndex (channel.key)}
						{#if channelIndex > 0}
							<div class="mx-1.5 my-2 h-px bg-border/60"></div>
						{/if}
						<div data-channel={channel.key} class="flex flex-col gap-1">
							{#each channel.models as model (model.model)}
								{@const selected = isSelected(channel.key, model.model)}
								{@const efforts = sortEfforts(model.efforts)}
								{@const level = effectiveThinking(efforts, harnessModelState.selected.thinking)}
								{@const effortOpen = effortTarget === rowId(channel.key, model.model)}
								<div class="relative rounded-md {selected ? 'bg-accent/50' : ''}">
									<div class="relative flex w-full items-center gap-1.5 rounded-md p-2 hover:bg-accent">
										<button
											type="button"
											class="absolute inset-0 rounded-md"
											aria-label={model.alias || model.model}
											onclick={() => void pick(channel, model)}
										></button>
										<span class="pointer-events-none relative z-10 flex min-w-0 flex-1 items-center gap-1.5">
											<span class="truncate text-xs">{model.alias || model.model}</span>
											{#if selected}
												<span class="size-1.5 shrink-0 rounded-full bg-success"></span>
											{/if}
										</span>
										{#if efforts.length > 0}
											{#if selected}
												<Button
													variant="outline"
													size="xs"
													data-effort-chip
													class="relative z-10 h-6 gap-1 rounded-full border-border bg-transparent px-2 font-normal dark:bg-transparent"
													aria-expanded={effortOpen}
													onclick={() => toggleEffort(channel.key, model.model)}
												>
													<MotionSwap as="span" token={effortPreview ?? level} preset="blur" duration={150}>{thinkingLabel(effortPreview ?? level)}</MotionSwap>
												</Button>
											{:else}
												<span
													class="pointer-events-none relative z-10 shrink-0 font-mono text-[0.58rem] text-muted-foreground/60"
												>
													{thinkingLabel(efforts[efforts.length - 1])}
												</span>
											{/if}
										{/if}
										<span
											class="pointer-events-none relative z-10 shrink-0 rounded-full bg-muted/40 px-1.5 py-0.5 font-mono text-[0.58rem] leading-none tabular-nums text-muted-foreground/90"
											title={t('harness.models.context')}
										>
											{contextLabel(model.context_window)}
										</span>
									</div>
								<!-- effort 步进面板：悬浮在行下方，拖动实时预览档位。 -->
									{#if effortOpen}
										<div class="absolute top-full right-0 z-20 mt-1" style:width={`min(100%, calc(${efforts.length} * 2.75rem + 1.25rem))`}>
											<MotionSwap token={effortTarget ?? ''} preset="rise" duration={180} distance={4} class="rounded-lg border border-border bg-muted p-2.5 shadow-xl">
												<div data-effort-panel>
													<EffortSlider
														levels={efforts}
														value={level}
														onchange={(next) => void applyEffort(channel.key, model.model, next)}
														onpreview={(next) => (effortPreview = next)}
													/>
												</div>
											</MotionSwap>
										</div>
									{/if}
								</div>
							{/each}
						</div>
					{:else}
						<p class="px-2 py-4 text-xs text-muted-foreground">{t('harness.models.empty')}</p>
					{/each}
				</div>
			</div>
			</div>
			<!-- 第二页：渠道卡片（只展示名称与 Base URL）。 -->
			<div
				class="h-full w-full shrink-0 overflow-y-auto p-2"
				role="tabpanel"
				aria-label={t('harness.models.tab.channels')}
				inert={tab !== 'channels' ? true : undefined}
			>
				<div class="flex flex-col gap-2">
					{#each harnessModelState.configuredChannels as channel (channel.key)}
						<button
							type="button"
							class="flex min-w-0 items-center gap-2 rounded-lg border border-border/70 bg-background/40 px-3 py-2 text-left transition-colors hover:bg-accent/60"
							onclick={() => void openChannel(channel)}
						>
							<span class="min-w-0 flex-1 truncate text-xs font-medium">{channel.name}</span>
							<span class="max-w-[55%] shrink-0 truncate font-mono text-[0.62rem] text-muted-foreground" title={channel.base_url}>{compactBaseUrl(channel.base_url)}</span>
						</button>
					{:else}
						<p class="px-2 py-4 text-xs text-muted-foreground">{t('harness.models.channels_empty')}</p>
					{/each}
				</div>
			</div>
				</div>
			</div>
		</MotionSwap>
	</Popover.Content>
</Popover.Root>

<ChannelDialog
	bind:this={channelDialog}
	headerPresets={channelStore.headerPresets}
	aliases={channelStore.aliases}
	monitors={channelStore.monitors}
	onsubmit={saveChannel}
	onprobe={(key, model) => channelStore.probe(key, model)}
/>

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
