<script lang="ts">
	// Harness 会话树：时间视图直接采用后端最近活动顺序；目录视图按仓库/目录拆分。
	// 组件只负责筛选、视图切换与渲染；排序由后端保证，目录拆分由 view_model 纯函数完成。
	// 使用 $kit 组件（Sidebar.* / Input / Tabs / ToggleGroup / Collapsible / Empty / Alert）
	// 保持与控制台其它域一致的视觉语言。
	import { onMount, tick } from 'svelte'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { Icon } from '$ui/icon/index.js'
	import * as Sidebar from '$kit/sidebar/index.js'
	import { Input } from '$kit/input/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import * as Tabs from '$kit/tabs/index.js'
	import * as ToggleGroup from '$kit/toggle-group/index.js'
	import * as Collapsible from '$kit/collapsible/index.js'
	import * as Empty from '$kit/empty/index.js'
	import * as Alert from '$kit/alert/index.js'
	import { harnessSessionState } from './session_state.svelte.js'
	import type { HarnessSessionSummary } from '$api'
	import SessionOption from './session_option.svelte'
	import SessionOptionArchived from './session_option_archived.svelte'
	import { splitSessionsByDirectory } from './view_model.js'
	import type { SessionTreeGroup } from './view_model.js'

	let {
		onNavigate,
		onOpenRequest = null,
		showShortcutHint = true,
	}: {
		onNavigate: (id: string) => void
		onOpenRequest?: (() => void) | null
		showShortcutHint?: boolean
	} = $props()

	// ── 组件状态 ───────────────────────────────────────────

	let tab = $state<'active' | 'archived'>('active')
	/// 时间视图保持后端最近活动顺序；目录视图只做拆分，不改变组内顺序。
	let viewMode = $state<'recent' | 'directory'>('recent')
	/// 搜索行展开输入框；关闭时清空查询，避免隐藏过滤。
	let searchOpen = $state(false)
	let query = $state('')
	let searchInput = $state<HTMLInputElement | null>(null)

	let expandedSessionId = $state<string | null>(null)
	/// 已折叠的目录段 key；默认全部展开。
	let collapsedGroups = $state<string[]>([])

	const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad|iPod/.test(navigator.platform)
	const searchShortcut = isMac ? '⌘K' : 'Ctrl K'

	onMount(() => {
		void harnessSessionState.refresh()
	})

	// ── 派生视图数据 ───────────────────────────────────────

	function filterByQuery(list: HarnessSessionSummary[]): HarnessSessionSummary[] {
		const term = query.trim().toLowerCase()
		if (!term) return list
		return list.filter((session) => {
			const title = (session.title ?? formatKey('harness.sessions.untitled', { id: session.session_id })).toLowerCase()
			return title.includes(term) || session.cwd.toLowerCase().includes(term)
		})
	}

	const filteredActive = $derived(filterByQuery(harnessSessionState.activeSessions))
	const filteredArchived = $derived(filterByQuery(harnessSessionState.archivedSessions))
	/// 目录段按输入顺序首次出现的位置排列；组内继续使用后端最近活动顺序。
	const activeDirectoryGroups = $derived(splitSessionsByDirectory(filteredActive))
	const archivedDirectoryGroups = $derived(splitSessionsByDirectory(filteredArchived))

	/// 入场队列按整张列表编号：每个目录段记录起始序号，跨段连续，避免各段并发。
	function groupOffsets(groups: SessionTreeGroup[]): number[] {
		let total = 0
		return groups.map((group) => {
			const offset = total
			total += group.sessions.length
			return offset
		})
	}
	const activeOffsets = $derived(groupOffsets(activeDirectoryGroups))
	const archivedOffsets = $derived(groupOffsets(archivedDirectoryGroups))

	// ── 交互动作 ───────────────────────────────────────────

	async function focusSearchOnShortcut(event: KeyboardEvent): Promise<void> {
		if (event.key.toLowerCase() !== 'k') return
		if (!(isMac ? event.metaKey : event.ctrlKey)) return
		event.preventDefault()
		onOpenRequest?.()
		await openSearch()
	}

	/// 搜索行原地展开输入框；再次点击图标或输入框失焦即退出。
	async function openSearch(): Promise<void> {
		searchOpen = true
		await tick()
		searchInput?.focus()
	}

	function closeSearch(): void {
		searchOpen = false
		query = ''
	}

	async function toggleSearch(): Promise<void> {
		if (searchOpen) closeSearch()
		else await openSearch()
	}

	function handleSearchKeydown(event: KeyboardEvent): void {
		if (event.key !== 'Escape') return
		if (query) query = ''
		else closeSearch()
	}

	/// 折叠状态按 key 维护：开关只改对应目录段的成员。
	function setGroupOpen(key: string, open: boolean): void {
		collapsedGroups = open
			? collapsedGroups.filter((item) => item !== key)
			: [...collapsedGroups, key]
	}

	function selectSession(session: HarnessSessionSummary): void {
		expandedSessionId = null
		harnessSessionState.select(session.session_id)
		onNavigate('harness-chat')
	}

	function openCreate(): void {
		expandedSessionId = null
		harnessSessionState.startCreate()
		onNavigate('harness-chat')
	}

	function toggleExpanded(sessionId: string): void {
		expandedSessionId = expandedSessionId === sessionId ? null : sessionId
	}

	/// 列表项依次入场：行序越靠后延迟越长，压到 8 档避免长列表等待。
	function rowDelay(index: number): number {
		return Math.min(index, 8) * 30
	}
</script>

<!-- ── 渲染片段：会话行、空态与目录段 ───────────────────── -->

<svelte:window onkeydown={focusSearchOnShortcut} />

{#snippet renderSessionOption(session: HarnessSessionSummary, archivedMode: boolean, delay: number)}
	{@const selected = !harnessSessionState.creating && session.session_id === harnessSessionState.selectedId}
	{#if archivedMode}
		<SessionOptionArchived {session} {delay} />
	{:else}
		<SessionOption
			{session}
			{selected}
			expanded={expandedSessionId === session.session_id}
			ontoggle={() => toggleExpanded(session.session_id)}
			onselect={selectSession}
			{delay}
		/>
	{/if}
{/snippet}

{#snippet renderSessionList(list: HarnessSessionSummary[], offset: number, archivedMode: boolean)}
	<Sidebar.Group class="px-3 pt-1 pb-1">
		<Sidebar.GroupContent>
			<Sidebar.Menu class="gap-1">
				{#each list as session, index (session.session_id)}
					{@render renderSessionOption(session, archivedMode, rowDelay(offset + index))}
				{/each}
			</Sidebar.Menu>
		</Sidebar.GroupContent>
	</Sidebar.Group>
{/snippet}

{#snippet renderEmpty(emptyText: string)}
	<div class="px-3 py-4">
		<Empty.Root class="border-dashed py-8">
			<Empty.Header>
				<Empty.Description class="text-xs">{emptyText}</Empty.Description>
			</Empty.Header>
		</Empty.Root>
	</div>
{/snippet}

{#snippet renderSessionBody(list: HarnessSessionSummary[], groups: SessionTreeGroup[], offsets: number[], archivedMode: boolean, emptyText: string)}
	{#if list.length === 0}
		{@render renderEmpty(emptyText)}
	{:else if viewMode === 'recent'}
		<!-- 时间视图不拆段：后端已经按置顶优先、最近活动倒序返回。 -->
		{@render renderSessionList(list, 0, archivedMode)}
	{:else}
		{#each groups as group, groupIndex (group.key)}
			{@const open = !collapsedGroups.includes(group.key)}
			<Collapsible.Root {open} onOpenChange={(next) => setGroupOpen(group.key, next)}>
				<!-- 目录段头：与下方行共用侧边栏的 8px 内边距，图标再内缩 8px 与行内容对齐。 -->
				<div class="px-2">
					<Collapsible.Trigger
						class="flex w-full items-center gap-1.5 rounded-md px-2 py-1.5 text-xs text-muted-foreground transition-colors hover:bg-sidebar-accent/50 hover:text-sidebar-accent-foreground"
						title={group.label}
					>
						<Icon name="folder" size={14} solid={!open} class="shrink-0" />
						<span class="min-w-0 flex-1 truncate text-left">{group.label}</span>
						<span class="shrink-0 tabular-nums">{group.sessions.length}</span>
					</Collapsible.Trigger>
				</div>
				<!-- 折叠动画与入场队列是两件事：队列只负责行挂载时依次出现（由 Tabs 的 key 重放），
				     折叠动画只负责段内容的展开/收起。内容常驻 DOM，用 grid 行高过渡实现双向动画；
				     收起时加 inert，避免隐藏内容仍可获得焦点。 -->
				<Collapsible.Content forceMount>
					<div
						class="grid transition-[grid-template-rows] duration-250 ease-out"
						style:grid-template-rows={open ? '1fr' : '0fr'}
						inert={!open}
					>
						<div class="min-h-0 overflow-hidden">
							{@render renderSessionList(group.sessions, offsets[groupIndex] ?? 0, archivedMode)}
						</div>
					</div>
				</Collapsible.Content>
			</Collapsible.Root>
		{/each}
	{/if}
{/snippet}

<Tabs.Root bind:value={tab} class="contents">
	<div class="flex h-full min-h-0 flex-col">
		<!-- 标题行：标题 + 当前 Tab 计数，独占一行。 -->
		<Sidebar.Header class="h-[calc(var(--header-height)+1rem)] shrink-0 flex-row items-center px-4">
			<div class="flex min-w-0 items-baseline gap-1.5">
				<h2 class="truncate text-lg font-semibold tracking-tight">
					{t('harness.sessions.title')}
				</h2>
				<span class="text-xs font-normal tabular-nums text-muted-foreground">
					{tab === 'active' ? filteredActive.length : filteredArchived.length}
				</span>
			</div>
		</Sidebar.Header>
		<!-- 长选项：新建会话与搜索各占一行，图标 + 名称左对齐。 -->
		<div class="px-2 pt-2">
			<Sidebar.Menu class="gap-1">
				<Sidebar.MenuItem>
					<Sidebar.MenuButton onclick={openCreate} data-testid="harness-new-session">
						<Icon name="plus" size={14} />
						<span class="truncate">{t('harness.sessions.create.title')}</span>
					</Sidebar.MenuButton>
				</Sidebar.MenuItem>
				<Sidebar.MenuItem>
					{#if searchOpen}
						<!-- 展开态：图标后直接是输入框，点击图标或失焦退出。 -->
						<div class="flex h-8 items-center gap-1 rounded-md bg-background/60 pr-1 pl-1">
							<IconButton
								size="sm"
								onclick={() => void toggleSearch()}
								aria-label={t('harness.sessions.search')}
								data-testid="harness-session-search-toggle"
							>
								<Icon name="search" size={14} />
							</IconButton>
							<Input
								type="search"
								bind:ref={searchInput}
								bind:value={query}
								onblur={closeSearch}
								onkeydown={handleSearchKeydown}
								class="h-7 min-w-0 flex-1 border-0 bg-transparent px-1 text-sm shadow-none focus-visible:ring-0"
								placeholder={t('harness.sessions.search_placeholder')}
								aria-label={t('harness.sessions.search_placeholder')}
								data-testid="harness-session-search"
							/>
						</div>
					{:else}
						<Sidebar.MenuButton
							onclick={() => void toggleSearch()}
							aria-expanded={searchOpen}
							data-testid="harness-session-search-toggle"
						>
							<Icon name="search" size={14} />
							<span class="truncate">{t('harness.sessions.search')}</span>
							{#if showShortcutHint}
								<kbd class="ml-auto whitespace-nowrap rounded border border-border bg-background px-1.5 py-0.5 text-[0.65rem] font-normal text-muted-foreground">
									{searchShortcut}
								</kbd>
							{/if}
						</Sidebar.MenuButton>
					{/if}
				</Sidebar.MenuItem>
			</Sidebar.Menu>
		</div>
		<!-- 工具栏：左侧切换时间/目录视图，右侧切换活跃/归档，两端对齐。 -->
		<div class="mt-4 mb-2 flex shrink-0 items-center gap-2 px-4" data-testid="harness-session-toolbar">
			<ToggleGroup.Root
				type="single"
				spacing={1}
				value={viewMode}
				onValueChange={(value) => value && (viewMode = value as 'recent' | 'directory')}
				class="h-auto gap-0 rounded-lg bg-muted p-1"
				aria-label={t('harness.sessions.view.label')}
			>
				<ToggleGroup.Item
					value="recent"
					class="size-7 rounded-md p-0 data-[state=on]:bg-background data-[state=on]:text-foreground data-[state=on]:shadow-sm [&_svg]:size-3.5!"
					aria-label={t('harness.sessions.view.recent')}
				>
					<Icon name="clock" size={14} />
				</ToggleGroup.Item>
				<ToggleGroup.Item
					value="directory"
					class="size-7 rounded-md p-0 data-[state=on]:bg-background data-[state=on]:text-foreground data-[state=on]:shadow-sm [&_svg]:size-3.5!"
					aria-label={t('harness.sessions.view.directory')}
				>
					<Icon name="folder" size={14} />
				</ToggleGroup.Item>
			</ToggleGroup.Root>
			<Tabs.List class="ml-auto h-auto p-1">
				<Tabs.Trigger
					value="active"
					class="size-7 flex-none p-0 [&_svg]:size-3.5!"
					aria-label={`${t('harness.sessions.active')} (${filteredActive.length})`}
				>
					<Icon name="messages-square" size={14} />
				</Tabs.Trigger>
				<Tabs.Trigger
					value="archived"
					class="size-7 flex-none p-0 [&_svg]:size-3.5!"
					aria-label={`${t('harness.sessions.archived')} (${filteredArchived.length})`}
				>
					<Icon name="archive" size={14} />
				</Tabs.Trigger>
			</Tabs.List>
		</div>
		{#if harnessSessionState.error}
			<Alert.Root variant="destructive" class="mx-3 mb-2 px-3 py-2">
				<Alert.Description class="text-xs">{harnessSessionState.error}</Alert.Description>
			</Alert.Root>
		{/if}

		<Tabs.Content value="active" class="min-h-0 flex-1 overflow-y-auto pb-3 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
			{#key tab}
				{@render renderSessionBody(
					filteredActive,
					activeDirectoryGroups,
					activeOffsets,
					false,
					query.trim() ? t('harness.sessions.search_empty') : t('harness.sessions.empty'),
				)}
			{/key}
		</Tabs.Content>

		<Tabs.Content value="archived" class="min-h-0 flex-1 overflow-y-auto pb-3 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
			{#key tab}
				{@render renderSessionBody(
					filteredArchived,
					archivedDirectoryGroups,
					archivedOffsets,
					true,
					query.trim() ? t('harness.sessions.search_empty') : t('harness.sessions.empty_archived'),
				)}
			{/key}
		</Tabs.Content>
	</div>
</Tabs.Root>
