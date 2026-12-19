<script lang="ts">
	// MobileStage：移动端外壳——一条轨道上三个面（nav | main | detail），
	// 围绕各自接缝翻折。这里没有浮层：nav 面停在 main pane 左侧，detail 面停在
	// 右侧，所以横向拖动看起来是一整块"面"在转动。
	//
	// 全部由一个连续偏移驱动：
	//   +navWidth = nav 展开，0 = 只有 main，-detailWidth = detail 展开
	// 拖动 1:1 跟手（不做比例加速，移多少就是多少）；越过两端静止位时有橡皮筋
	// 阻尼；松手交给弹簧收敛。手机宽度不足以靠距离跨过两条接缝，所以松手时按
	// 甩动速度做前向投影再选静止位——慢拖走一格，快甩才跨到对面。
	//
	// 页面内容由 shell 以 `pageArea` 注入（路由归它管）；本组件只管舞台、
	// 拖拽模型与 dock 装配。
	import type { Snippet } from 'svelte'
	import { Spring } from 'svelte/motion'
	import { t } from '$i18n/index.svelte.js'
	import { scrollPresence } from '$helper/scroll_intent.svelte.js'
	import { cn } from '$helper/utils.js'
	import type { NavDomain } from '$router/nav.js'
	import { navItemLabel } from '$router/nav.js'
	import { NavigationIcon } from '$ui/icon/index.js'
	import MotionSwap from './motion_swap.svelte'
	import DomainSidebar from './domain_sidebar.svelte'
	import MainDock from './main_dock.svelte'
	import DetailDock from './detail_dock.svelte'
	import DetailPane from './detail_pane.svelte'
	import { useDetail } from './detail.svelte.js'
	import { decideSwipeAxis } from './swipe_axis.js'

	let {
		domains,
		activeDomain,
		activeDomainId,
		activeItemId,
		onSelectDomain,
		onNavigate,
		pageArea,
		dockVisible,
	}: {
		domains: NavDomain[]
		activeDomain: NavDomain | undefined
		activeDomainId: string
		activeItemId: string
		onSelectDomain: (id: string) => void
		onNavigate: (id: string) => void
		pageArea: Snippet<[openSidebar: () => void]>
		dockVisible: boolean
	} = $props()

	const detail = useDetail()

	/** nav 面的静止状态；detail 面的状态在 DetailState 里。 */
	let navOpen = $state(false)
	let dragging = $state(false)

	/** 服务端/首帧拿不到视口时的兜底宽度（px）。 */
	const FALLBACK_VIEWPORT_PX = 390
	let viewportWidth = $state(
		typeof window === 'undefined' ? FALLBACK_VIEWPORT_PX : window.innerWidth,
	)
	// 侧栏是抽屉而不是整页：按手机宽度的白银比（1:√2）取短边，再封顶 340px。
	const navWidth = $derived(Math.min(viewportWidth / Math.SQRT2, 340))
	const detailWidth = $derived(viewportWidth)

	// 运动：收敛交给弹簧，拖动时用 `instant` 绕过它。
	// 刚度 0.15 / 阻尼 0.8 能到位且不过冲，避免半开的面越过静止位露出一角。
	const shift = new Spring(0, { stiffness: 0.15, damping: 0.8, precision: 0.5 })
	/** 越过外侧静止位后的阻尼行程上限（px），到顶后不再跟随。 */
	const OVERDRAG_PX = 90
	/** 决断性甩动的前向投影时长（ms）。 */
	const FLICK_PROJECTION_MS = 220
	/** 松手速度（px/ms）低于此值只按距离吸附。 */
	const FLICK_MIN = 0.5
	/**
	 * 甩动还必须"走过一段"：短促一抽不算翻页。低于 FLICK_MIN_TRAVEL 完全不投影；
	 * 投影按距离线性爬坡到 FLICK_FULL_TRAVEL，甩得不够远就只带一半。
	 */
	const FLICK_MIN_TRAVEL = 24
	const FLICK_FULL_TRAVEL = 100
	/** 离开中间位需要跨过的面板宽度比例（越大越难翻页）；0.26 约一百像素即可过线，但小抖动仍会弹回。 */
	const SNAP_RATIO = 0.26

	const shiftValue = $derived(shift.current)
	// 同一时刻只有一个面展开，因此两个进度不会同时增长。
	const navProgress = $derived(Math.min(1, Math.max(0, shiftValue / navWidth)))
	const detailProgress = $derived(Math.min(1, Math.max(0, -shiftValue / detailWidth)))

	// 面落定后才可交互；否则拖动交接时半开的面会吞掉下一次点击。
	const navSettled = $derived(!dragging && navProgress > 0.95)
	const detailSettled = $derived(!dragging && detailProgress > 0.95)

	// 抽屉是覆盖在主页面上的 sheet：主面不动，左右面各自平移。
	const navOffset = $derived(Math.max(-navWidth, Math.min(0, shiftValue - navWidth)))
	const detailOffset = $derived(Math.min(detailWidth, Math.max(0, shiftValue + detailWidth)))

	// nav 面列出的域就是路由所在域。
	const navDomain = $derived(activeDomain)
	/** 抽屉的两种内容：会话树与汇总菜单。 */
	let navMode = $state<'tree' | 'menu'>('tree')
	/** 菜单模式汇总的域；harness 自己就是会话树，不再列入。 */
	const menuGroups = $derived(
		domains
			.filter((domain) => domain.id !== 'harness' && !domain.utility)
			.map((domain) => ({
				id: domain.id,
				labelKey: domain.labelKey,
				items: domain.sections.flatMap((section) => section.items),
			}))
			.filter((group) => group.items.length > 0),
	)
	// 每个激活面板一枚 dock；胶囊来自 kit，内容各不相同。
	// 目前只有右侧详情面保留 dock；左侧抽屉只放会话树。
	const dockKind = $derived(detail.open ? 'detail' : navOpen ? null : 'main')
	/// Harness 聊天页不显示主导航 dock；详情 dock（关闭按钮）与窗口 dock 仍保留。
	const dockHidden = $derived(activeDomainId === 'harness' && dockKind === 'main')
	// detail dock 跟随详情正文的滚动意图让位；icon-rail 是侧栏自己的入口，
	// 不受 main 面板滚动意图影响，侧栏打开时始终可见。
	const showDock = $derived(
		!dockKind ? false : dockKind === 'detail' ? detail.intent.dockVisible : dockVisible,
	)
	const dockPresence = scrollPresence(() => showDock)

	let stageEl = $state<HTMLElement | null>(null)

	// 静止位是两个展开标志的函数：程序化打开（页面调 detail.show()、面板关闭按钮、
	// 点导航）写的是同一个偏移量。手指正占用轨道时，effect 不插手。
	$effect(() => {
		const detailOpen = detail.open
		const nav = navOpen
		const navW = navWidth
		const detailW = detailWidth
		if (dragging) return
		void shift.set(detailOpen ? -detailW : nav ? navW : 0)
	})

	function openNav(): void {
		navOpen = true
		detail.close()
	}

	function closeNav(): void {
		navOpen = false
		navMode = 'tree'
	}


	function closeDetail(): void {
		detail.close()
	}

	// 跳页总是回到 main pane；hash 监听同时覆盖浏览器前进/后退与链接引起的变更。
	function handleNavigate(id: string): void {
		onNavigate(id)
		closeNav()
		detail.close()
	}

	function handleSelectDomain(id: string): void {
		onSelectDomain(id)
		closeNav()
		detail.close()
	}

	type DragState = {
		id: number
		x0: number
		y0: number
		/** Track offset when the gesture began. */
		shift0: number
		lastX: number
		lastT: number
		velocity: number
		/** 本次手势里观察到的最快瞬时速度，松手时比最后一次增量更可靠。 */
		peak_velocity: number
		axis: 'h' | null
	}
	let drag: DragState | null = null

	/** 松手前若已静止超过此时长（ms），视为"停下再松手"，不吃甩动投影。 */
	const FLICK_IDLE_CUTOFF_MS = 120

	/**
	 * 橡皮筋：越过外侧静止位后轨道仍会移动，但收益递减——拖过头读作阻力而不是
	 * 硬停；最大位移受 OVERDRAG_PX 限制。
	 */
	function withRubber(value: number): number {
		if (value > navWidth) {
			const over = value - navWidth
			return navWidth + (OVERDRAG_PX * over) / (over + OVERDRAG_PX)
		}
		if (value < -detailWidth) {
			const over = -value - detailWidth
			return -detailWidth - (OVERDRAG_PX * over) / (over + OVERDRAG_PX)
		}
		return value
	}

	/**
	 * 按投影偏移选静止位。用 SNAP_RATIO（而不是半个面板）让中间位更"黏"：
	 * 慢拖除非明显越过，否则停在 main pane。
	 */
	function restFor(projected: number): number {
		if (projected > navWidth * SNAP_RATIO) return navWidth
		if (projected < -detailWidth * SNAP_RATIO) return -detailWidth
		return 0
	}

	/** 三个静止位：0 详情、1 主面板、2 侧栏。 */
	function restAt(index: number): number {
		switch (index) {
			case 0:
				return -detailWidth
			case 1:
				return 0
			default:
				return navWidth
		}
	}

	function nearestRest(value: number): number {
		if (value < -detailWidth / 2) return 0
		if (value > navWidth / 2) return 2
		return 1
	}

	/** 一次手势最多跨一个面：从任何静止位只能到相邻位，甩得再猛也不会连翻两页。 */
	function oneStep(value: number, origin: number): number {
		const index = nearestRest(origin)
		const low = restAt(index == 0 ? 0 : index - 1)
		const high = restAt(index == 2 ? 2 : index + 1)
		return Math.min(high, Math.max(low, value))
	}

	// 指针事件同时覆盖手指、笔与鼠标。单纯点击不捕获指针，按钮照常工作；
	// 只有拖动锁定水平方向后才开始捕获。
	function onPointerDown(event: PointerEvent): void {
		if (!event.isPrimary || event.button !== 0) {
			drag = null
			return
		}
		const target = event.target as HTMLElement
		// 文本输入框保留原生选择拖动。
		if (target.closest('input, textarea, select, [contenteditable="true"]')) return
		drag = {
			id: event.pointerId,
			x0: event.clientX,
			y0: event.clientY,
			shift0: shiftValue,
			lastX: event.clientX,
			lastT: performance.now(),
			velocity: 0,
			peak_velocity: 0,
			axis: null,
		}
	}

	function onPointerMove(event: PointerEvent): void {
		if (!drag || event.pointerId !== drag.id) return
		const dx = event.clientX - drag.x0
		const dy = event.clientY - drag.y0
		if (!drag.axis) {
			switch (decideSwipeAxis(dx, dy)) {
				case 'h': {
					drag.axis = 'h'
					stageEl?.setPointerCapture(event.pointerId)
					// 鼠标拖动在锁定方向前会先拉出文本选区；清掉它，让 .dragging 的
					// user-select:none 生效。
					window.getSelection()?.removeAllRanges()
					event.preventDefault()
					break
				}
				// 竖向滚动优先，这次手势不属于翻面。
				case 'v': {
					drag = null
					return
				}
				default: return
			}
		}
		dragging = true
		// 1:1 跟手；限制在一次手势一个面之内。
		void shift.set(withRubber(oneStep(drag.shift0 + dx, drag.shift0)), { instant: true })
		const now = performance.now()
		const instant = (event.clientX - drag.lastX) / Math.max(now - drag.lastT, 1)
		// 指数平滑抑制单次事件的抖动；峰值保留整段手势的最快一刻。
		drag.velocity = drag.velocity * 0.6 + instant * 0.4
		if (Math.abs(instant) > Math.abs(drag.peak_velocity)) drag.peak_velocity = instant
		drag.lastX = event.clientX
		drag.lastT = now
	}

	function onPointerUp(event: PointerEvent): void {
		if (!drag || event.pointerId !== drag.id) return
		const axis = drag.axis
		// 停住再松手不算猛甩：速度按离最后一次移动的时长线性衰减。
		const idleMs = performance.now() - drag.lastT
		const decay = idleMs > FLICK_IDLE_CUTOFF_MS ? 0 : 1 - idleMs / FLICK_IDLE_CUTOFF_MS
		const rawVelocity = Math.abs(drag.peak_velocity) > Math.abs(drag.velocity) ? drag.peak_velocity : drag.velocity
		const velocity = rawVelocity * decay
		const traveled = Math.abs(shiftValue - drag.shift0)
		const origin = drag.shift0
		drag = null
		if (!axis) return
		// 甩动 = 速度 + 距离：几像素的快抽不能翻页，投影随拖动距离增长。
		const flick = Math.abs(velocity) >= FLICK_MIN && traveled >= FLICK_MIN_TRAVEL
		const ramp = Math.min(1, traveled / FLICK_FULL_TRAVEL)
		const projected = flick
			? shiftValue + velocity * FLICK_PROJECTION_MS * ramp
			: shiftValue
		const target = oneStep(restFor(projected), origin)
		navOpen = target > 0
		if (target < 0) detail.openPane()
		else detail.close()
		dragging = false
		void shift.set(target)
	}

	function onPointerCancel(): void {
		drag = null
		dragging = false
	}

	// Chrome Android 会把横向拖动读成“过度滚动返回”；非 passive 的 touchmove
	// 在锁定横向后 preventDefault，才能把这次手势留给翻面。竖向滚动不受影响。
	let touchOrigin: { x: number; y: number } | null = null

	function onTouchStart(event: TouchEvent): void {
		const touch = event.touches[0]
		touchOrigin = touch ? { x: touch.clientX, y: touch.clientY } : null
	}

	function onTouchMove(event: TouchEvent): void {
		if (!touchOrigin || event.touches.length !== 1) return
		const touch = event.touches[0]
		const dx = touch.clientX - touchOrigin.x
		const dy = touch.clientY - touchOrigin.y
		// 比翻面更早判定：Chrome 的过度滚动导航在最初几像素就启动，
		// 等到 10px 再 preventDefault 已经晚了。竖向仍归页面滚动。
		if (Math.abs(dx) > 2 && Math.abs(dx) >= Math.abs(dy)) event.preventDefault()
	}

	function onTouchEnd(): void {
		touchOrigin = null
	}

	$effect(() => {
		const element = stageEl
		if (!element) return
		element.addEventListener('touchstart', onTouchStart, { passive: true })
		element.addEventListener('touchmove', onTouchMove, { passive: false })
		element.addEventListener('touchend', onTouchEnd, { passive: true })
		element.addEventListener('touchcancel', onTouchEnd, { passive: true })
		return () => {
			element.removeEventListener('touchstart', onTouchStart)
			element.removeEventListener('touchmove', onTouchMove)
			element.removeEventListener('touchend', onTouchEnd)
			element.removeEventListener('touchcancel', onTouchEnd)
		}
	})

	// 只在面打开时压一条同 URL 的历史哨兵：返回手势弹掉它时我们关面，
	// URL 不变。面没打开时不动历史，正常返回仍然可用。
	let historyGuard = false

	function dropHistoryGuard(): void {
		if (!historyGuard) return
		historyGuard = false
		// 栈顶仍是哨兵才回退，避免撤掉一次真实导航。
		if (history.state?.kymidoPane) history.back()
	}

	$effect(() => {
		const open = navOpen || detail.open
		if (!open) return
		if (!historyGuard) {
			history.pushState({ kymidoPane: true }, '', window.location.href)
			historyGuard = true
		}
		return dropHistoryGuard
	})

	$effect(() => {
		function onPopState(): void {
			if (!historyGuard) return
			historyGuard = false
			navOpen = false
			detail.close()
		}
		window.addEventListener('popstate', onPopState)
		return () => window.removeEventListener('popstate', onPopState)
	})

	function handleResize(): void {
		viewportWidth = window.innerWidth
	}

	function handleHashChange(): void {
		if (navOpen) closeNav()
	}
</script>

<svelte:window onresize={handleResize} onhashchange={handleHashChange} />

<div
	class={cn('mobile-stage', dragging && 'dragging')}
	role="presentation"
	style:--sw="{navWidth}px"
	style:--dw="{detailWidth}px"
	bind:this={stageEl}
	onpointerdown={onPointerDown}
	onpointermove={onPointerMove}
	onpointerup={onPointerUp}
	onpointercancel={onPointerCancel}
>
	<aside
		class="mobile-nav"
		style:transform={`translate3d(${navOffset}px, 0, 0)`}
		inert={navProgress < 0.05 || undefined}
		data-pane="nav"
	>
		{#if navMode === 'menu'}
			<header class="mobile-nav-header">
				<h2 class="min-w-0 truncate text-base font-semibold tracking-tight">
					{t('relay.nav.group.settings')}
				</h2>
			</header>
		{:else if !navDomain?.sidebar}
			<header
				class={cn('mobile-nav-header', navDomain?.headerBordered === true && 'border-b border-border/60')}
			>
				<h2 class="min-w-0 truncate text-base font-semibold tracking-tight">
					{navDomain ? t(navDomain.labelKey) : ''}
				</h2>
			</header>
		{/if}
		<div class="mobile-nav-list">
			<MotionSwap token={navMode} preset="rise" duration={220} distance={6}>
				{#if navMode === 'tree'}
					{#if !navDomain?.utility}
						{#key navDomain?.id}
							<DomainSidebar
								domain={navDomain}
								{activeItemId}
								onNavigate={handleNavigate}
								onOpenRequest={openNav}
								showShortcutHint={false}
								searchable={navDomain?.searchable !== false}
							/>
						{/key}
					{/if}
				{:else}
					<div class="mobile-nav-menu">
						{#each menuGroups as group (group.id)}
							<p class="mobile-nav-menu-group">{t(group.labelKey)}</p>
							{#each group.items as item (item.id)}
								<button
									type="button"
									class="mobile-nav-menu-item"
									onclick={() => handleNavigate(item.id)}
								>
									<NavigationIcon name={item.icon} size={16} />
									<span class="truncate">{navItemLabel(item)}</span>
								</button>
							{/each}
						{/each}
					</div>
				{/if}
			</MotionSwap>
		</div>
		<div class="mobile-nav-footer">
			<button
				type="button"
				class="mobile-nav-mode"
				onclick={() => (navMode = navMode === 'tree' ? 'menu' : 'tree')}
			>
				{#if navMode === 'tree'}
					<NavigationIcon name="layout-grid" size={16} />
					<span>{t('relay.nav.group.settings')}</span>
				{:else}
					<NavigationIcon name="messages-square" size={16} />
					<span>{t('harness.sessions.title')}</span>
				{/if}
			</button>
		</div>
		</aside>

	<div class="mobile-main" data-pane="main" inert={navSettled || detailSettled || undefined}>
		{@render pageArea(openNav)}
	</div>

	<aside
		class="mobile-detail"
		style:transform={`translate3d(${detailOffset}px, 0, 0)`}
		inert={detailProgress < 0.05 || undefined}
		data-pane="detail"
	>
		<DetailPane mobile />
	</aside>

	<button
		type="button"
		class="scrim scrim-clear"
		style="left: var(--sw); opacity: {Math.min(1, Math.max(0, (navProgress - 0.5) * 2))}; pointer-events: {navSettled ? 'auto' : 'none'};"
		onclick={closeNav}
		aria-label={t('common.close')}
		aria-hidden={!navSettled}
		tabindex={-1}
		data-testid="mobile-scrim"
	></button>
	<button
		type="button"
		class="scrim"
		style="left: 0; right: auto; width: calc(100% - var(--dw)); opacity: {Math.min(1, Math.max(0, (detailProgress - 0.5) * 2))}; pointer-events: {detailSettled ? 'auto' : 'none'};"
		onclick={closeDetail}
		aria-label={t('common.close')}
		aria-hidden={!detailSettled}
		tabindex={-1}
		data-testid="mobile-detail-scrim"
	></button>
</div>

{#if dockKind && !dockHidden}
	<div
		class="dock-visibility"
		style:opacity={dockPresence.current}
		style:transform={`translate3d(0, ${(1 - dockPresence.current) * 12}px, 0)`}
		inert={!showDock}
		aria-hidden={!showDock || undefined}
	>
		<MotionSwap token={dockKind} preset="rise" duration={260} distance={8} class="dock-swap">
			{#if dockKind === 'detail'}
				<DetailDock actions={detail.view?.actions ?? []} onClose={closeDetail} />
			{:else}
				<MainDock
					{domains}
					activeId={activeDomainId}
					onSelect={handleSelectDomain}
				/>
			{/if}
		</MotionSwap>
	</div>
{/if}

<style>
	/* 舞台：固定视口的 3D 视窗，轨道承载三个面。 */
	.mobile-stage {
		position: fixed;
		inset: 0;
		z-index: 30;
		/* 用 clip 而不是 hidden：hidden 仍是滚动容器，聚焦离屏面会把整条轨道
		 * 横向滚走。 */
		overflow: clip;
		background-color: var(--background);
		color: var(--foreground);
		/* 纵向保持原生滚动；横向拖动归手势。 */
		touch-action: pan-y;
	}
	.mobile-stage.dragging {
		user-select: none;
		-webkit-user-select: none;
	}
	.mobile-nav {
		position: absolute;
		inset-block: 0;
		left: 0;
		z-index: 30;
		display: flex;
		flex-direction: column;
		width: var(--sw);
		overflow: hidden;
		background-color: var(--background);
		border-radius: 0 var(--panel-radius) var(--panel-radius) 0;
		box-shadow: var(--panel-shadow);
		will-change: transform;
	}

	.mobile-nav-header {
		display: flex;
		flex: none;
		align-items: center;
		height: calc(var(--header-height) + 1rem);
		padding: 0.5rem 1rem;
	}

	.mobile-nav-list {
		min-height: 0;
		flex: 1 1 0%;
		overflow-y: auto;
		padding-bottom: 1rem;
		touch-action: pan-y;
	}

	/* 悬浮 dock 盖在底部，正文由各面自己让出空间。 */
	.mobile-nav-footer {
		flex: none;
		padding: 0.5rem;
		border-top: 1px solid var(--border);
	}

	.mobile-nav-mode {
		display: flex;
		width: 100%;
		height: 2.25rem;
		align-items: center;
		gap: 0.5rem;
		border-radius: calc(var(--radius) - 2px);
		padding: 0 0.625rem;
		font-size: 0.8rem;
		color: var(--muted-foreground);
	}
	.mobile-nav-mode:hover {
		background-color: var(--sidebar-accent);
		color: var(--sidebar-accent-foreground);
	}

	.mobile-nav-menu {
		display: flex;
		flex-direction: column;
		gap: 0.125rem;
		padding: 0 0.75rem 1rem;
	}
	.mobile-nav-menu-group {
		margin-top: 0.75rem;
		padding: 0 0.5rem 0.25rem;
		font-size: 0.62rem;
		letter-spacing: 0.08em;
		text-transform: uppercase;
		color: var(--muted-foreground);
	}
	.mobile-nav-menu-item {
		display: flex;
		height: 1.875rem;
		align-items: center;
		gap: 0.5rem;
		border-radius: calc(var(--radius) - 2px);
		padding: 0 0.5rem;
		font-size: 0.8rem;
		color: var(--foreground);
	}
	.mobile-nav-menu-item:hover {
		background-color: var(--sidebar-accent);
	}

	.mobile-main {
		position: absolute;
		inset: 0;
		z-index: 0;
		display: flex;
		flex-direction: column;
		min-width: 0;
		overflow: hidden;
		background-color: var(--background);
	}

	.mobile-detail {
		position: absolute;
		inset-block: 0;
		right: 0;
		z-index: 30;
		display: flex;
		flex-direction: column;
		width: var(--dw);
		overflow: hidden;
		background-color: var(--background);
		box-shadow: var(--panel-shadow);
		will-change: transform;
	}
	/* 悬浮 dock 也盖住右侧面，所以正文要预留底部空间。 */
	.mobile-detail :global(.detail-pane-body) {
		padding-bottom: calc(6rem + env(safe-area-inset-bottom));
	}
	/* 顶部预留由 DetailPane 自己按实测头部高度计算，这里不能连 --flush
	 * 的 0 上边距一起覆盖。 */
	.mobile-detail :global(.detail-pane-body.detail-pane-body--flush) {
		padding-top: var(--detail-top, 0px);
	}

	/* dock 自身是 fixed；这层包装只负责切换动效（必须有自己的盒子，
	 * display:contents 会让 opacity 动画失效）。 */
	.dock-visibility {
		position: fixed;
		inset: 0;
		z-index: 39;
		pointer-events: none;
		will-change: opacity, transform;
	}
	:global(.dock-swap) {
		position: fixed;
		inset: 0;
		z-index: 40;
		pointer-events: none;
	}
	:global(.dock-swap > *) {
		pointer-events: auto;
	}
	/* 只在真正移动时提升为合成层，静止时不占额外图层。 */
	.mobile-stage.dragging .mobile-nav,
	.mobile-stage.dragging .mobile-main,
	.mobile-stage.dragging .mobile-detail {
		will-change: transform;
	}

	/* 两种翻面共用一个遮罩形状，各自设置覆盖范围。 */
	.scrim {
		position: absolute;
		top: 0;
		right: 0;
		bottom: 0;
		z-index: 20;
		height: auto;
		width: auto;
		border: 0;
		border-radius: 0;
		padding: 0;
		background-color: var(--scrim);
		touch-action: pan-y;
	}
	.scrim:hover {
		background-color: var(--scrim);
	}
	/* 左侧抽屉不再压暗主页面，只保留一个透明的点击接收层。 */
	.scrim-clear,
	.scrim-clear:hover {
		background-color: transparent;
	}
</style>
