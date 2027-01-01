<script lang="ts">
	// `ConsoleShell` — 控制台外壳。
	//
	// 面板划分（整套外壳统一用词）：
	//   左  = sidebar    （IconRail + 页面侧栏，合为一张卡）
	//   中  = main pane  （页面卡：浮层页头、正文、状态栏）
	//   右  = detail pane（页面自有的记录视图；不叫 "sheet"，
	//                     sheet 专指临时浮层）
	// 桌面：rail + sidebar + main pane + 可选 detail pane 排成一行。
	// 移动：MobileStage——一条轨道上的三个面（nav | main | detail），绕接缝翻折。
	// 导航规格由入口注入 —— 入口即 App.svelte，产品组装面，
	// 通过 `domains` 传入；路由状态、hash 监听与错误页，
	// 都属于入口的路由模块。
	import { t } from '$i18n/index.svelte.js'
	import { router } from '$router/router.svelte.js'
	import { domainDefaultHash, navItemLabel, resolveHash, type NavDomain, type NavItem, type PageModule, type ResolvedRoute } from '$router/nav.js'
	import * as Sidebar from '$kit/sidebar/index.js'
	import { IsMobile } from '$kit/sidebar/hooks/is_mobile.svelte.js'
	import { Separator } from '$kit/separator/index.js'
	import { Icon, NavigationIcon } from '$ui/icon/index.js'
	import IconRail from './icon_rail.svelte'
	import MobileStage from './mobile_stage.svelte'
	import DomainSidebar from './domain_sidebar.svelte'
	import NavMenu from './nav_menu.svelte'
	import { navMenu } from './nav_menu.svelte.js'
	import { PageActionState, providePageActions } from './page_actions.svelte.js'
	import { createPageHeaderStore, providePageHeader } from './page_header.js'
	import { DetailState, provideDetail } from './detail.svelte.js'
	import { MainPaneScrollState, provideMainPaneScroll } from './main_pane_scroll.svelte.js'
	import { ChromeState, provideChrome } from './chrome.svelte.js'
	import Page from './page.svelte'
	import NavigationLoading from './navigation_loading.svelte'
	import DetailPane from './detail_pane.svelte'
	import { getApiRequestSequence, waitForApiIdle } from '$api'
	import { cn } from '$helper/utils.js'
	import { Tween } from 'svelte/motion'
	import { cubicInOut } from 'svelte/easing'
	import { onDestroy } from 'svelte'

	let { domains }: { domains: NavDomain[] } = $props()

	providePageActions(new PageActionState())
	const pageHeader = createPageHeaderStore()
	providePageHeader(pageHeader)
	const mainPaneScroll = new MainPaneScrollState()
	provideMainPaneScroll(mainPaneScroll)
	// 每个视口只保留一个外壳实例：移动端得到折叠舞台，
	// 桌面端保留轨道 + 离屏侧边栏。
	const isMobileQuery = new IsMobile()
	const isMobile = $derived(isMobileQuery.current)
	// 上下浮层的可见性由外壳统一持有：顶栏、主导航 dock、页面底部区域
	// 都消费同一份结论，因此可以在同一拍一起出现或一起让位。
	// 滚动意图直接复用主面板那一个实例，方向与保护带不会出现第二份。
	// 滚动让位只在窄屏启用：宽屏纵向空间充足，顶栏与 dock 常驻。
	const chrome = new ChromeState(mainPaneScroll.intent, () => isMobileQuery.current)
	provideChrome(chrome)
	// 详情状态位于两套布局之上：页面调 `useDetail().show(...)`，外壳只摆外框。
	// 桌面不做 pane（web 后续用 sheet），因此只有移动端 detail 面消费它。
	const detail = new DetailState()
	provideDetail(detail)

	const headerVisible = $derived(chrome.visible)
	// 顶栏的渐隐带与内容共用同一个补间值淡出，和底部输入区、主导航 dock 同一拍。
	const headerVeil = $derived(chrome.presence.current)

	let sidebarOpen = $state(true)
	// 移动端分支仍需要侧边栏上下文供 kit 菜单按钮使用；
	// 折叠舞台掌握真正的开合状态，因此这个值永远不会被切换。
	let mobileProviderOpen = $state(false)
	// 同一个补间值驱动间距宽度、面板位置、遮罩与边框淡出。
	// 没有任何元素独立过渡，因此不会出现中间折缝。
	const collapse = new Tween(0, { duration: 420, easing: cubicInOut })
	let panelHidden = $derived(!sidebarOpen && collapse.current === 1)

	$effect(() => {
		void collapse.set(sidebarOpen ? 0 : 1)
	})

	function go(id: string) {
		const targetHash = `#${id}`
		const targetRoute = resolveHash(domains, targetHash)
		if (!targetRoute) {
			cancelTransition()
			window.location.hash = targetHash
			return
		}
		if (
			route &&
			route.domain === targetRoute.domain &&
			route.section === targetRoute.section &&
			route.item === targetRoute.item
		) {
			if (goTargetId) cancelTransition()
			return
		}
		const crossDomain = !route || targetRoute.domain !== route.domain
		beginTransition(targetRoute, targetHash, true, crossDomain)
	}

	// Selecting a rail domain navigates to its default page, if it has one.
	function selectDomain(id: string) {
		const d = domains.findIndex((domain) => domain.id === id)
		if (d >= 0) go(domainDefaultHash(domains, d))
	}

	// 以当前 domains 解析：router 内部的 domains 可能在动态导航数据
	// 并入前就固定下来，越界索引会让主面板整个不渲染。
	const route = $derived(resolveHash(domains, router.activeHash))

	function itemById(id: string): NavItem | undefined {
		if (!id) return undefined
		for (const domain of domains) {
			for (const section of domain.sections) {
				const item = section.items.find((entry) => entry.id === id)
				if (item) return item
			}
		}
		return undefined
	}
	const activeDomain = $derived(route ? domains[route.domain] : domains[0])
	// 账户/工具域仍参与路由，但不进 rail 与 dock 的域列表。
	const primaryDomains = $derived(domains.filter((domain) => !domain.utility))
	const activeSection = $derived(
		route ? activeDomain?.sections[route.section] : activeDomain?.sections[0],
	)
	const activeItem = $derived(route ? activeSection?.items[route.item] : undefined)
	const activeId = $derived(activeItem?.id ?? '')
	const activeTitle = $derived(activeItem ? navItemLabel(activeItem) : '')
	// 顶栏 `#` 标题、侧栏搜索与分隔线都由导航数据声明，
	// 外壳不认任何具体业务域。
	const showItemTitle = $derived(activeDomain?.showItemTitle === true)
	const sidebarSearchable = $derived(activeDomain?.searchable !== false)
	const sidebarHeaderBordered = $derived(activeDomain?.headerBordered === true)
	const currentPage = $derived(activeItem?.page ?? null)
	// 保留的 detail view 带有产出它的页面的 snippet，不能比页面活得久。
	// 页面会因路由变化或断点切换（移动/桌面整棵分支重建）而销毁，两者都要清空。
	$effect(() => {
		void route
		void isMobile
		detail.clear()
		pageHeader.set(null)
	})

	// —— 导航过渡 ——
	// Every navigation shows a skeleton for at least one second. Same-domain
	// navigation uses the bottom dot capsule; crossing domains uses a static
	// theme-matched loading curtain. Initial API work may extend the hold, but never
	// prevent a bounded reveal.
	const QUIET_MS = 140 // API quiet period after the target page mounts.
	const MIN_LOADING_MS = 1000 // Keep the loading state visible for a full second.
	const CURTAIN_MAX_HOLD_MS = 2800 // Bound the full-screen loading curtain.
	const REVEAL_CAPSULE_MS = 420 // Match the capsule exit Tween.
	const SAFETY_MS = 12000 // Bound the capsule if requests never settle.

	type NavTransition = {
		generation: number
		targetItemId: string
		crossDomain: boolean
		startedAt: number
		revealScheduled: boolean
		snapshotSequence: number
		apiWaitStarted: boolean
	}

	let transition = $state<NavTransition | null>(null)
	let phase = $state<'loading' | 'reveal'>('loading')
	let pageSettled = $state(false)
	let apiIdle = $state(false)

	// Guard asynchronous callbacks against rapid navigation and stale replies.
	let generation = 0
	let rafId = 0
	let revealTimer = 0
	let capTimer = 0
	let idleController: AbortController | null = null
	let goTargetId = ''
	let lastActiveId: string | null = null
	let lastDomain = -1
	// Reduced motion removes movement, not the minimum skeleton hold.
	const reduceMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
	function motionReduced(): boolean {
		return reduceMotionQuery.matches
	}

	function clearTimers() {
		idleController?.abort()
		idleController = null
		if (rafId) {
			cancelAnimationFrame(rafId)
			rafId = 0
		}
		if (revealTimer) {
			clearTimeout(revealTimer)
			revealTimer = 0
		}
		if (capTimer) {
			clearTimeout(capTimer)
			capTimer = 0
		}
	}
	function cancelTransition() {
		generation++
		clearTimers()
		transition = null
		phase = 'loading'
		pageSettled = false
		apiIdle = false
		goTargetId = ''
	}

	function handleHashChange() {
		if (!goTargetId) return
		const changedRoute = resolveHash(domains, window.location.hash)
		const changedItemId = changedRoute ? itemIdAt(changedRoute) : ''
		if (changedItemId !== goTargetId) cancelTransition()
	}

	function itemIdAt(targetRoute: ResolvedRoute): string {
		return (
			domains[targetRoute.domain]?.sections[targetRoute.section]?.items[targetRoute.item]?.id ?? ''
		)
	}

	function beginTransition(
		targetRoute: ResolvedRoute,
		targetHash: string,
		deferHash: boolean,
		crossDomain: boolean,
	) {
		const gen = ++generation
		clearTimers()
		const targetItemId = itemIdAt(targetRoute)
		// Snapshot before hash / module loading so only subsequent requests count.
		// Start the idle wait after the page mounts to include its onMount requests.
		const snapshotSequence = getApiRequestSequence()
		transition = {
			generation: gen,
			targetItemId,
			crossDomain,
			startedAt: performance.now(),
			revealScheduled: false,
			snapshotSequence,
			apiWaitStarted: false,
		}
		phase = 'loading'
		pageSettled = false
		apiIdle = false

		// Timed fallbacks ensure transitions cannot stay visible indefinitely.
		if (crossDomain) {
			// A stalled request must not leave a full-screen black view indefinitely.
			capTimer = window.setTimeout(() => reveal(gen), CURTAIN_MAX_HOLD_MS)
		} else {
			// A stalled same-domain request must not leave the capsule indefinitely.
			capTimer = window.setTimeout(() => {
				if (gen !== generation) return
				pageSettled = true
				apiIdle = true
				maybeFinish(gen)
			}, SAFETY_MS)
		}

		goTargetId = deferHash ? targetItemId : ''
		if (deferHash) {
			// Two animation frames let the feedback render before triggering chunk
			// loading and its data requests.
			rafId = requestAnimationFrame(() => {
				rafId = requestAnimationFrame(() => {
					rafId = 0
					if (gen !== generation) return
					window.location.hash = targetHash
				})
			})
		}
	}

	// Reveal the page after loading; keep transition cleanup generation-scoped.
	function reveal(gen: number) {
		if (gen !== generation) return
		if (phase !== 'loading') return
		if (!transition) return
		clearTimers()
		phase = 'reveal'
		const revealMs = motionReduced() || transition.crossDomain ? 0 : REVEAL_CAPSULE_MS
		revealTimer = window.setTimeout(() => {
			if (gen !== generation) return
			transition = null
			phase = 'loading'
		}, revealMs)
	}

	function maybeFinish(gen: number) {
		if (gen !== generation) return
		if (phase !== 'loading') return
		const tr = transition
		if (!tr) return
		// Both modes wait for page readiness and the initial API quiet period.
		if (!pageSettled || !apiIdle) return
		if (!tr.revealScheduled) {
			const wait = MIN_LOADING_MS - (performance.now() - tr.startedAt)
			if (wait > 0) {
				tr.revealScheduled = true
				revealTimer = window.setTimeout(() => reveal(gen), wait)
				return
			}
			tr.revealScheduled = true
		}
		reveal(gen)
	}

	// Accept readiness only from the currently targeted, still-loading page.
	function handlePageSettled(_ok: boolean, settledLoader: () => Promise<PageModule>) {
		const tr = transition
		if (!tr || phase !== 'loading') return
		if (settledLoader !== currentPage || activeId !== tr.targetItemId) return
		pageSettled = true
		// Start the API quiet wait after the page has launched onMount requests.
		if (!tr.apiWaitStarted) {
			tr.apiWaitStarted = true
			const gen = tr.generation
			idleController = new AbortController()
			void waitForApiIdle(tr.snapshotSequence, QUIET_MS, idleController.signal).then(
				() => {
					if (gen !== generation) return
					apiIdle = true
					maybeFinish(gen)
				},
				() => {},
			)
		}
		maybeFinish(tr.generation)
	}

	// History navigation starts feedback after the hash changes. Leaving the
	// console for auth or error routes clears any pending transition.
	$effect(() => {
		const id = activeId
		const r = route
		// Record the initial route and still run its loading transition: the first
		// page must wait for its dynamic import and initial API quiet period
		// before it can play the block entrance instead of flashing in late data.
		if (lastActiveId === null) {
			lastActiveId = id
			lastDomain = r?.domain ?? -1
			if (r) beginTransition(r, `#${id}`, false, false)
			return
		}
		if (id === lastActiveId) return
		lastActiveId = id
		const prevDomain = lastDomain
		lastDomain = r?.domain ?? -1
		if (id === goTargetId) {
			goTargetId = ''
			return
		}
		if (!r) {
			cancelTransition()
			return
		}
		goTargetId = ''
		const crossDomain = prevDomain >= 0 ? prevDomain !== r.domain : true
		beginTransition(r, `#${id}`, false, crossDomain)
	})


	// 冷启动时 router 可能持有过期导航结构（如动态条目尚未并入 domains），
	// 把当前 hash 解析成越界条目，主面板不渲染任何页面。落到默认条目自愈：
	// hashchange 会让 router 用同一份结构重新解析，越界条目回到有效索引。
	$effect(() => {
		if (!route || activeItem) return
		const fallback = domainDefaultHash(domains, 0)
		if (fallback) window.location.hash = `#${fallback}`
	})
	onDestroy(() => {
		generation++
		clearTimers()
	})
	// 过渡期间优先渲染目标页的骨架：hash 推迟两帧才更新，否则第一帧会闪旧页骨架。
	const pendingSkeleton = $derived(
		(transition ? itemById(transition.targetItemId) : undefined)?.skeleton ?? activeItem?.skeleton,
	)

</script>
<svelte:window onhashchange={handleHashChange} />
{#snippet pageBody()}
	{#if currentPage}
		<Page
			skeleton={pendingSkeleton}
			loader={currentPage}
			loading={transition !== null && phase === 'loading'}
			onSettled={handlePageSettled}
		/>
	{/if}
{/snippet}

{#snippet navigationLoading()}
	{#if transition}
		{#key transition.generation}
			<NavigationLoading
				mode={isMobile || !transition.crossDomain ? 'capsule' : 'curtain'}
				{phase}
				label={t('shell.nav.loading')}
			/>
		{/key}
	{/if}
{/snippet}

{#if isMobile}
	<Sidebar.Provider bind:open={mobileProviderOpen}>
		<MobileStage
			domains={primaryDomains}
			{activeDomain}
			activeDomainId={activeDomain?.id ?? ''}
			activeItemId={activeId}
			onSelectDomain={selectDomain}
			onNavigate={go}
			dockVisible={chrome.visible}
			dockPresence={chrome.presence.current}
		>
			{#snippet pageArea()}
				<header
					class={cn(
						'site-header',
						(showItemTitle || $pageHeader) && 'item-title-header',
						$pageHeader?.leading && 'two-row',
					)}
					style:--header-veil={headerVeil}
					inert={!headerVisible || undefined}
					aria-hidden={!headerVisible}
				>
					{#if $pageHeader}
						{@const headerMeta = $pageHeader}
						<div class="flex min-w-0 flex-1 flex-col justify-center">
							<span class="truncate text-sm font-medium leading-none text-foreground">
								{headerMeta.title}
							</span>
							{#if headerMeta.leading}
								<div class="mt-px flex min-w-0 items-center text-xs leading-none text-foreground">
									{@render headerMeta.leading()}
								</div>
							{:else if headerMeta.subtitle}
								<span
									class="truncate font-mono text-[0.6875rem] text-foreground"
									title={headerMeta.subtitleTitle ?? headerMeta.subtitle}
									data-testid="page-header-subtitle"
								>
									{headerMeta.subtitle}
								</span>
							{/if}
						</div>
						<div class="flex shrink-0 items-center gap-1">
							{#if headerMeta.trailing}{@render headerMeta.trailing()}{/if}
						</div>
					{:else if showItemTitle && activeTitle}
						<div class="flex min-w-0 flex-1 items-center gap-2 text-sm font-semibold">
							<Icon name="hash" size={16} class="text-foreground shrink-0" />
							<span class="truncate">{activeTitle}</span>
						</div>
					{/if}
					<!-- 导航按钮无条件渲染：harness 隐藏 dock 后它是唯一导航入口，
					     不能依赖页面已 set header（无会话瞬态两者皆无）。 -->
					<button
						type="button"
						class="flex size-8 shrink-0 items-center justify-center rounded-full text-foreground transition-colors hover:bg-muted hover:text-foreground"
						onclick={() => navMenu.show()}
						aria-label={t('dock.aria')}
						title={t('dock.aria')}
						data-testid="header-nav-btn"
					>
						<Icon name="more-horizontal" size={16} />
					</button>
				</header>
				<section class="app-panel">
					<div
						id="panel-scroll"
						class="app-panel-body"
						class:no-dock={activeDomain?.id === 'harness'}
						class:leading-header={!!$pageHeader?.leading}
						{@attach mainPaneScroll.attachViewport}
					>
						{@render pageBody()}
					</div>
				</section>
				{@render navigationLoading()}
			{/snippet}
		</MobileStage>
	</Sidebar.Provider>
{:else}
	<div class={cn('app-shell', panelHidden && 'panel-hidden')} style:--collapse={collapse.current}>
		<IconRail
			domains={primaryDomains}
			activeId={activeDomain?.id ?? ''}
			onSelect={selectDomain}
		/>
		<Sidebar.Provider bind:open={sidebarOpen}>
			<Sidebar.Root variant="inset" collapsible="offcanvas" side="left" class="px-0">
				{#if !activeDomain?.sidebar}
					<Sidebar.Header class={sidebarHeaderBordered ? 'border-b border-border/60' : ''}>
						<div class="flex min-w-0 flex-1 items-center gap-2">
							<h2 class="min-w-0 truncate text-base font-semibold tracking-tight">
								{activeDomain ? t(activeDomain.labelKey) : ''}
							</h2>
						</div>
					</Sidebar.Header>
				{/if}
				<Sidebar.Content>
					{#if !activeDomain?.utility}
						{#key activeDomain?.id}
							<DomainSidebar
								domain={activeDomain}
								activeItemId={activeId}
								onNavigate={go}
								onOpenRequest={() => (sidebarOpen = true)}
								searchable={sidebarSearchable}
							/>
						{/key}
					{/if}
				</Sidebar.Content>
			</Sidebar.Root>
			<Sidebar.Inset class="md:mb-0 overflow-hidden">
				<!-- 两个等宽面排成一条轨道：详情打开时整条轨道左移一格，
				     详情从右侧滑入并顶替 main pane（而不是盖在上面的浮层）。 -->
				<div class={cn('pane-track', detail.open && 'detail-open')}>
					<div class="pane-face" inert={detail.open || undefined}>
						<header
							class={cn('site-header', (showItemTitle || $pageHeader) && 'item-title-header')}
						>
							<Sidebar.Trigger />
							<Separator orientation="vertical" class="site-header-sep" />
							{#if $pageHeader}
								<div class="flex min-w-0 flex-1 flex-col leading-tight">
									<span class="truncate text-sm font-medium text-foreground">
										{$pageHeader.title}
									</span>
									{#if $pageHeader.leading}
										<div class="mt-px flex min-w-0 items-center text-xs leading-none text-foreground">
											{@render $pageHeader.leading()}
										</div>
									{:else if $pageHeader.subtitle}
										<span
											class="truncate font-mono text-[0.6875rem] text-foreground"
											title={$pageHeader.subtitleTitle ?? $pageHeader.subtitle}
											data-testid="page-header-subtitle"
										>
											{$pageHeader.subtitle}
										</span>
									{/if}
								</div>
								<div class="flex shrink-0 items-center gap-1">
									{#if $pageHeader.trailing}{@render $pageHeader.trailing()}{/if}
								</div>
							{:else if showItemTitle && activeTitle}
								<div class="flex min-w-0 flex-1 items-center gap-2 text-sm font-semibold">
									<Icon name="hash" size={16} class="text-foreground shrink-0" />
									<span class="truncate">{activeTitle}</span>
								</div>
							{/if}
						</header>
						<section class="app-panel">
							<div id="panel-scroll" class="app-panel-body" class:no-dock={activeDomain?.id === 'harness'} {@attach mainPaneScroll.attachViewport}>
								{@render pageBody()}
							</div>
						</section>
					</div>
{@render navigationLoading()}
				<div class="pane-face" inert={!detail.open || undefined}>
					<DetailPane />
				</div>
			</div>
			</Sidebar.Inset>
		</Sidebar.Provider>
	</div>
{/if}

<NavMenu />

<style>
	/* 外壳布局（自 tokens.css 迁来）：轨道 + 侧边栏 + 内容。 */
	.app-shell {
		display: flex;
		height: 100svh;
		overflow: hidden;
		padding: var(--shell-gap);
		background-color: var(--background);
		color: var(--foreground);
		/* 卡片外围留白：rail 与侧栏合为一张卡，页面卡是第二张。 */
		--shell-gap: 0.25rem;
		--rail-width: 3rem;
		--panel-radius: var(--radius);
	}
	/* 该包裹元素由 `Sidebar.Provider`（子组件）渲染，作用域
	 * 样式无法触达它 —— 因此使用 :global。 */
	.app-shell > :global([data-slot='sidebar-wrapper']) {
		flex: 1 1 0%;
		min-width: 0;
		min-height: 0;
		height: 100%;
		background-color: transparent;
	}
	/* 侧边栏与面板共用同一表面色；kit 的 sidebar token 与此不同。 */
	.app-shell :global([data-slot='sidebar-inner']) {
		background-color: var(--background);
		/* 内容与面板、其边框走同一个补间退场。 */
		opacity: clamp(0, calc(1 - var(--collapse) * 1.3), 1);
	}
	/* kit 的 Inset 内边距会在侧边栏表面上下留出空隙。
	 * 轨道与侧边栏是一张卡片：折缝处的分隔线归轨道所有，
	 * 外角为圆角，并有一侧边框朝向页面面板。 */
	.app-shell :global([data-slot='sidebar-container']) {
		top: var(--shell-gap);
		bottom: var(--shell-gap);
		height: auto;
		padding-block: 0;
		overflow: hidden;
		border: 1px solid var(--border);
		border-left: 0;
		border-radius: 0 var(--panel-radius) var(--panel-radius) 0;
		transition: none !important;
		inset-inline-start: calc(var(--shell-gap) + var(--rail-width) - var(--sidebar-width) * var(--collapse)) !important;
		-webkit-mask-image: linear-gradient(to right, transparent 0, var(--background) var(--sidebar-width));
		mask-image: linear-gradient(to right, transparent 0, var(--background) var(--sidebar-width));
		-webkit-mask-size: calc(100% + var(--sidebar-width)) 100%;
		mask-size: calc(100% + var(--sidebar-width)) 100%;
		-webkit-mask-repeat: no-repeat;
		mask-repeat: no-repeat;
		-webkit-mask-position: calc(var(--sidebar-width) * (var(--collapse) - 1)) 0;
		mask-position: calc(var(--sidebar-width) * (var(--collapse) - 1)) 0;
		border-top-color: color-mix(in srgb, var(--border) calc((1 - var(--collapse)) * 100%), transparent);
		border-right-color: color-mix(in srgb, var(--border) calc((1 - var(--collapse)) * 100%), transparent);
		border-bottom-color: color-mix(in srgb, var(--border) calc((1 - var(--collapse)) * 100%), transparent);
	}
	.app-shell :global([data-slot='sidebar-gap']) {
		width: calc(var(--sidebar-width) * (1 - var(--collapse))) !important;
		transition: none !important;
	}
	.app-shell.panel-hidden :global([data-slot='sidebar-container']) {
		visibility: hidden;
	}
	/* 页面面板共用同一个补间：其左边缘、边框与圆角，
	 * 随轨道、以及面板滑到其后的过程同步柔化。 */
	.app-shell :global([data-slot='sidebar-inset']) {
		margin: 0 0 0 calc(var(--shell-gap) * (1 - var(--collapse)));
		border: 1px solid var(--border);
		border-left-color: color-mix(in srgb, var(--border) calc((1 - var(--collapse)) * 100%), transparent);
		border-top-left-radius: calc(var(--panel-radius) * (1 - var(--collapse)));
		border-bottom-left-radius: calc(var(--panel-radius) * (1 - var(--collapse)));
		border-top-right-radius: var(--panel-radius);
		border-bottom-right-radius: var(--panel-radius);
		overflow: hidden;
		box-shadow: none;
		transition: none;
	}


	/* 顶栏：浮在滚动页面之上。不再是整块实心条：一条贴着标题的渐隐带，
	 * 越往下越透，进入中段之前视线就完全交还内容；没有下边界线。
	 * 模糊同样用遮罩自上而下淡出，避免出现一块边缘生硬的磨砂板。 */
	.site-header {
		/* 固定高度让顶栏在有内容与否时都保持稳定。 */
		position: absolute;
		inset-inline: 0;
		top: 0;
		z-index: 20;
		height: calc(var(--header-height) + 1rem);
		display: flex;
		align-items: center;
		gap: 0.5rem;
		padding: 0.5rem 1rem;
		background-color: transparent;
		pointer-events: none;
	}
	/* 渐隐带只比标题高一点点：色块窄，遮挡范围小，中段保持完全通透。
	 * 让位时由 --header-veil 统一淡出渐隐带与内容（见下方子元素规则）。 */
	.site-header::before {
		content: '';
		position: absolute;
		inset-inline: 0;
		top: 0;
		height: calc(100% + 0.25rem);
		pointer-events: none;
		opacity: var(--header-veil, 1);
		background-image: linear-gradient(
			to bottom,
			color-mix(in srgb, var(--background) 94%, transparent) 0%,
			color-mix(in srgb, var(--background) 72%, transparent) 42%,
			transparent 82%
		);
		-webkit-backdrop-filter: blur(12px) saturate(120%);
		backdrop-filter: blur(12px) saturate(120%);
		-webkit-mask-image: linear-gradient(to bottom, #000 0%, #000 30%, transparent 78%);
		mask-image: linear-gradient(to bottom, #000 0%, #000 30%, transparent 78%);
		transition: opacity 160ms ease-out;
	}
	/* 页面声明标题时不再是「实心条 + 分隔线」：只把渐隐带压深一档，
	 * 保证标题可读，边界仍旧不存在。 */
	.site-header.item-title-header::before {
		background-image: linear-gradient(
			to bottom,
			color-mix(in srgb, var(--background) 96%, transparent) 0%,
			color-mix(in srgb, var(--background) 76%, transparent) 44%,
			transparent 82%
		);
	}
	/* 标题与按钮必须压在渐隐带之上：::before 是绝对定位，会画在静态定位的
	 * 子元素上面，导致文字被那层半透明底罩住、看起来像被截断。
	 * 内容与渐隐带同用 --header-veil 淡出：顶栏与底部输入区必须同显同隐，
	 * 只淡背板会让“让位”时标题仍留在页面上，看起来只有一半收起。 */
	.site-header > :global(*) {
		position: relative;
		z-index: 1;
		pointer-events: auto;
		opacity: var(--header-veil, 1);
		transition: opacity 120ms ease-out;
	}
	/* 页面声明 leading 内容（如目录选择器）时顶栏扩成两行：标题一行、入口一行。
	 * 高度与滚动区让位都走同一变量，过渡时不会露缝。 */
	.site-header.two-row {
		height: calc(var(--header-height) * 2 - 0.25rem);
		padding-block: 0.5rem;
		transition: height 180ms ease;
	}
	.app-panel-body.leading-header {
		padding-top: calc(var(--header-height) * 2 - 0.125rem);
		transition: padding-top 180ms ease;
	}
	/* 与面板头部同高；卡片内部不加分隔线。 */
	.app-shell :global([data-slot='sidebar-header']) {
		height: calc(var(--header-height) + 1rem);
		display: flex;
		flex-direction: row;
		align-items: center;
		padding: 0.5rem 1rem;
	}
	/* 通过传入 className（Separator）设置样式的元素不在本
	 * 组件作用域内 —— 因此使用 :global。 */
	.app-shell :global(.site-header-sep) {
		margin: 0 0.25rem;
	}

	/* 内容面板：填满 inset 的剩余高度；只有正文滚动。 */
	.app-panel {
		position: relative;
		z-index: 1;
		display: flex;
		min-height: 0;
		flex: 1 1 0%;
		flex-direction: column;
	}
	.app-panel-body {
		min-height: 0;
		min-width: 0;
		flex: 1 1 0%;
		overflow-y: auto;
		overflow-x: hidden;
		/* 主面板滚动条隐藏：仍可滚动，只是不画条。 */
		scrollbar-width: none;
		/* 顶栏与状态条是浮层：给滚动加内边距，让静止的
		 * 内容避开两者，同时滚动中的内容在其下淡出。 */
		padding: calc(var(--header-height) + 1.5rem) 1rem 3rem;
		font-size: var(--text-sm);
	}
	.app-panel-body::-webkit-scrollbar {
		display: none;
	}
	/* 页面排版归属于承载滚动内容区的外壳。
	 * 子页面元素需要 :global，因为 Svelte 会为其标记限定作用域。 */
	.app-panel-body :global(h1) {
		font-size: var(--text-2xl);
		line-height: 1.4;
	}
	.app-panel-body :global(p.text-muted-foreground) {
		font-size: var(--text-xs);
	}
	@media (min-width: 640px) {
		.app-panel-body {
			padding: calc(var(--header-height) + 1.5rem) 1.5rem 3.5rem;
		}
	}
	@media (min-width: 768px) {
		/* 内部滚动页面无需为外层滚动预留大块底部空白。 */
		.app-panel-body:has(> :global([data-page-layout='fill'])) {
			padding-bottom: 0;
		}
	}
	/* 移动端：浮动 dock 浮在页面之上，因此正文为它预留空间。 */
	@media (max-width: 767px) {
		.app-panel-body {
			padding-bottom: calc(4.75rem + env(safe-area-inset-bottom));
		}
		/* Harness 页隐藏主导航 dock：不再为它预留底部空间。 */
		.app-panel-body.no-dock {
			padding-bottom: env(safe-area-inset-bottom);
		}
	}

	/* 桌面端详情：与 main pane 等宽的第二面，排在轨道右侧。
	 * 打开时整条轨道左移 100%，详情从右边滑入顶替 main pane。
	 * 用 transform 而不是改宽度：位移走合成层，且两面始终保持满宽，
	 * 内部文本不会在过渡中反复重排。 */
	.pane-track {
		position: relative;
		display: flex;
		min-height: 0;
		flex: 1 1 0%;
		height: 100%;
		transition: transform 260ms cubic-bezier(0.32, 0.72, 0, 1);
	}
	.pane-track.detail-open {
		transform: translate3d(-100%, 0, 0);
	}
	.pane-face {
		display: flex;
		min-width: 0;
		flex: 0 0 100%;
		flex-direction: column;
		position: relative;
		height: 100%;
		background-color: var(--background);
	}
	/* 详情面自有左边界，滑入后它落在原 main pane 的左边缘。 */
	.pane-face + .pane-face {
		border-left: 1px solid var(--border);
	}
	/* 详情面在桌面已经落在 inset 卡片内部，卡片自己的圆角与边框负责外形，
	 * 内层不再重复描边。 */
	.pane-face :global([data-slot='detail-pane']) {
		border: 0;
	}
	@media (prefers-reduced-motion: reduce) {
		.pane-track,
		.site-header::before,
		.site-header > :global(*),
		.site-header.two-row,
		.app-panel-body.leading-header {
			transition: none;
		}
	}
</style>
