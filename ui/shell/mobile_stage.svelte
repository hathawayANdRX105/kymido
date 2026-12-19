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
	import MotionSwap from './motion_swap.svelte'
	import DomainSidebar from './domain_sidebar.svelte'
	import MainDock from './main_dock.svelte'
	import IconRailDock from './icon_rail_dock.svelte'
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
	/**
	 * nav 面打开时列出的域。侧栏 dock 只改它、不路由：浏览域不能移动 main pane。
	 */
	let browsingDomainId = $state<string | null>(null)
	let dragging = $state(false)

	/** 服务端/首帧拿不到视口时的兜底宽度（px）。 */
	const FALLBACK_VIEWPORT_PX = 390
	let viewportWidth = $state(
		typeof window === 'undefined' ? FALLBACK_VIEWPORT_PX : window.innerWidth,
	)
	// 侧栏是抽屉而不是整页：宽度收窄，右侧仍露出一点主面板。
	const navWidth = $derived(Math.min(viewportWidth * 0.86, 340))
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

	// 折叠角在过渡中途最大、两端静止位回到 0：停住时是平的，移动时才绕接缝弯折。
	const navFold = $derived(Math.sin(navProgress * Math.PI) * 14)
	const detailFold = $derived(Math.sin(detailProgress * Math.PI) * 14)
	// main pane 绕"正在移动的那条接缝"弯折。静止时两个折叠角都是 0，
	// 因此切换旋转原点不会产生可见跳动。
	const pageFold = $derived(detailProgress > 0 ? -detailFold : navFold)
	const pageOrigin = $derived(detailProgress > 0 ? '100% 50%' : '0% 50%')

	// nav 面列出的域：正在浏览的域优先于路由所在域。
	const navDomain = $derived(
		browsingDomainId
			? (domains.find((domain) => domain.id === browsingDomainId) ?? activeDomain)
			: activeDomain,
	)
	// 每个激活面板一枚 dock；胶囊来自 kit，内容各不相同。
	const dockKind = $derived(detail.open ? 'detail' : navOpen ? 'icon-rail' : 'main')
	/// Harness 聊天页不显示主导航 dock；详情 dock（关闭按钮）与窗口 dock 仍保留。
	const dockHidden = $derived(activeDomainId === 'harness' && dockKind === 'main')
	// detail dock 跟随详情正文的滚动意图让位；icon-rail 是侧栏自己的入口，
	// 不受 main 面板滚动意图影响，侧栏打开时始终可见。
	const showDock = $derived(
		dockKind === 'detail'
			? detail.intent.dockVisible
			: dockKind === 'icon-rail' || dockVisible,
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
		// 离开该面时丢弃"浏览中的域"，下次打开从路由所属域开始。
		browsingDomainId = null
	}

	/**
	 * 侧栏 dock：点域只切换侧栏列表，不路由、不关闭。
	 * 再点一次已经被列出的域，则进入该域的默认页面（tab 再点回到根页）。
	 */
	function browseDomain(id: string): void {
		if (id === (navDomain?.id ?? activeDomainId)) {
			handleSelectDomain(id)
			return
		}
		browsingDomainId = id
	}

	function closeDetail(): void {
		detail.close()
	}

	// 跳页总是回到 main pane；hash 监听同时覆盖浏览器前进/后退与链接引起的变更。
	function handleNavigate(id: string): void {
		onNavigate(id)
		closeNav()
	}

	function handleSelectDomain(id: string): void {
		onSelectDomain(id)
		closeNav()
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
		if (decideSwipeAxis(touch.clientX - touchOrigin.x, touch.clientY - touchOrigin.y) === 'h') {
			event.preventDefault()
		}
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

	// Android 的返回手势发生在页面之外，页面取消不了。移动端常驻一条同 URL 的
	// 历史哨兵：手势只会弹掉它，我们立即补回并把面收回 main pane，URL 不变。
	// 这是有意的“返回键只回 main”：代价是无法用返回键离开控制台。
	let guardedUrl = ''
	let historyGuard = false

	function pushHistoryGuard(): void {
		history.pushState({ kymidoGuard: true }, '', guardedUrl)
		historyGuard = true
	}

	function onPopState(): void {
		navOpen = false
		detail.close()
		pushHistoryGuard()
	}

	function onHashChange(event: HashChangeEvent): void {
		// 返回手势引发的 hash 变化：地址已经被推回，忽略。
		if (window.location.href !== event.newURL) return
		guardedUrl = window.location.href
		pushHistoryGuard()
	}

	$effect(() => {
		guardedUrl = window.location.href
		pushHistoryGuard()
		window.addEventListener('popstate', onPopState)
		window.addEventListener('hashchange', onHashChange)
		return () => {
			window.removeEventListener('popstate', onPopState)
			window.removeEventListener('hashchange', onHashChange)
			if (historyGuard && history.state?.kymidoGuard) history.back()
		}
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
	<div
		class={cn('mobile-track', dragging && 'dragging')}
		style:transform={`translate3d(${shiftValue - navWidth}px, 0, 0)`}
	>
		<aside
			class="mobile-nav"
			style:transform={`rotateY(${-navFold}deg)`}
			inert={navProgress < 0.05 || undefined}
			data-pane="nav"
		>
			{#if !navDomain?.sidebar}
				<header
					class={cn('mobile-nav-header', navDomain?.headerBordered === true && 'border-b border-border/60')}
				>
					<h2 class="min-w-0 truncate text-base font-semibold tracking-tight">
						{navDomain ? t(navDomain.labelKey) : ''}
					</h2>
				</header>
			{/if}
			<div class="mobile-nav-list">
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
			</div>
		</aside>

		<div
			class="mobile-main"
			style:transform-origin={pageOrigin}
			style:transform={`rotateY(${pageFold}deg)`}
			data-pane="main"
			inert={navSettled || detailSettled || undefined}
		>
			{@render pageArea(openNav)}
		</div>

		<aside
			class="mobile-detail"
			style:transform={`rotateY(${detailFold}deg)`}
			inert={detailProgress < 0.05 || undefined}
			data-pane="detail"
		>
			<DetailPane mobile />
		</aside>
	</div>

	<button
		type="button"
		class="scrim"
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

{#if !dockHidden}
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
			{:else if dockKind === 'icon-rail'}
				<IconRailDock
					{domains}
					activeDomainId={navDomain?.id ?? activeDomainId}
					onSelect={browseDomain}
				/>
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
		perspective: 1100px;
		perspective-origin: 50% 50%;
		background-color: var(--background);
		color: var(--foreground);
		/* 纵向保持原生滚动；横向拖动归翻面手势。 */
		touch-action: pan-y;
	}
	.mobile-stage.dragging {
		user-select: none;
		-webkit-user-select: none;
	}
	.mobile-track {
		display: flex;
		width: calc(100% + var(--sw) + var(--dw));
		height: 100%;
		/* 故意用 flat：这里的 preserve-3d 会让 Chromium 跳过子面的命中测试，
		 * 按钮画得出来却点不到。每个面各自 transform，折叠效果不受影响。 */
		transform-style: flat;
	}

	.mobile-nav {
		display: flex;
		flex: none;
		flex-direction: column;
		width: var(--sw);
		height: 100%;
		overflow: hidden;
		background-color: var(--background);
		transform-origin: 100% 50%;
		backface-visibility: hidden;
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

	.mobile-main {
		position: relative;
		display: flex;
		flex: 1 1 0%;
		flex-direction: column;
		min-width: 0;
		height: 100%;
		overflow: hidden;
		background-color: var(--background);
		backface-visibility: hidden;
		box-shadow: var(--panel-shadow);
	}

	.mobile-detail {
		display: flex;
		flex: none;
		flex-direction: column;
		width: var(--dw);
		height: 100%;
		overflow: hidden;
		background-color: var(--background);
		transform-origin: 0% 50%;
		backface-visibility: hidden;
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
	.mobile-stage.dragging .mobile-track,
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
</style>
