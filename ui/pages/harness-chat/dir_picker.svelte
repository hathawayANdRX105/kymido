<script lang="ts">
	// 目录选择主体：上方是「最近使用」，下方是 PanelTree（纵向面板栈）。
	// 最近使用存在服务端（sessions.db 的 recent_dirs 表）：确认时记住，长按删除。
	// 长按动画仿 ActionIcon 三态：按住进度 → 转圈 → 打钩 → 收起。
	// 自身不带浮层外壳，由目录 chip 以底部抽屉承载。
	import { onMount } from 'svelte'
	import { fade, scale } from 'svelte/transition'
	import { t } from '$i18n/index.svelte.js'
	import {
		harnessDirs,
		harnessForgetRecentDir,
		harnessRecentDirs,
		harnessRememberRecentDir,
		type HarnessDirEntry,
	} from '$api'
	import { Button } from '$kit/button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { Spinner } from '$ui/icon/animated/spinner/index.js'
	import { PanelTree, type PanelTreeNode } from '$kit/panel-tree/index.js'

	let {
		close,
		initialPath = '',
		onConfirm,
	}: {
		/** 选择确认后由主体通知外壳关闭抽屉。 */
		close: () => void
		initialPath?: string
		onConfirm: (path: string) => void
	} = $props()

	/** 长按多久算删除手势（毫秒）。 */
	const HOLD_MS = 550
	/** 删除动画：loading→success 各停留多久。 */
	const DELETE_LOADING_MS = 320
	const DELETE_SUCCESS_MS = 520

	/** 与服务端 RECENT_DIRS_LIMIT 对齐：本地回退时最多留几条。 */
	const RECENT_LIMIT = 8

	let selectedPath = $state('')
	let loadingRoot = $state(false)
	let errorText = $state<string | null>(null)
	let rootNode = $state<PanelTreeNode | null>(null)
	let recents = $state<string[]>([])

	// 每条 chip 的长按状态：进行中的删除按 path 计时/区分阶段。
	type DeletePhase = 'holding' | 'deleting' | 'done'
	let deletePhase = $state<Record<string, DeletePhase>>({})
	let holdTimer: ReturnType<typeof setTimeout> | null = null
	let holdPath: string | null = null
	let suppressClickPath: string | null = null

	onMount(() => {
		void loadRecents()
		void loadRoot()
		return () => {
			if (holdTimer !== null) clearTimeout(holdTimer)
		}
	})

	async function loadRecents(): Promise<void> {
		try {
			recents = await harnessRecentDirs()
		} catch {
			// 读失败不阻塞目录树（后端不可用时列表就为空）。
		}
	}

	/** 只显示路径最后一段；根/结尾斜杠时退回完整路径。 */
	function lastSegment(path: string): string {
		const trimmed = path.replace(/\/+$/, '')
		const idx = trimmed.lastIndexOf('/')
		const last = idx >= 0 && idx < trimmed.length - 1 ? trimmed.slice(idx + 1) : trimmed
		// 尾名过长时截断，避免单条占满整行。
		return last.length > 24 ? `${last.slice(0, 23)}…` : last
	}

	// ── 长按删除 ─────────────────────────────────────────

	function startHold(path: string): void {
		if (deletePhase[path]) return
		clearHold()
		holdPath = path
		deletePhase = { ...deletePhase, [path]: 'holding' }
		holdTimer = setTimeout(() => void runDelete(path), HOLD_MS)
	}

	function cancelHold(): void {
		if (holdTimer !== null) clearTimeout(holdTimer)
		holdTimer = null
		if (holdPath && deletePhase[holdPath] === 'holding') {
			const rest = { ...deletePhase }
			delete rest[holdPath]
			deletePhase = rest
		}
		holdPath = null
	}

	async function runDelete(path: string): Promise<void> {
		clearHold()
		suppressClickPath = path
		deletePhase = { ...deletePhase, [path]: 'deleting' }
		try {
			await harnessForgetRecentDir(path)
		} catch {
			// 删除失败：回到 idle，留在列表里。
			const rest = { ...deletePhase }
			delete rest[path]
			deletePhase = rest
			return
		}
		await new Promise<void>((resolve) => setTimeout(resolve, DELETE_LOADING_MS))
		deletePhase = { ...deletePhase, [path]: 'done' }
		await new Promise<void>((resolve) => setTimeout(resolve, DELETE_SUCCESS_MS))
		recents = recents.filter((item) => item !== path)
		const rest = { ...deletePhase }
		delete rest[path]
		deletePhase = rest
		if (selectedPath === path) selectedPath = ''
		setTimeout(() => (suppressClickPath = null), 0)
	}

	function clearHold(): void {
		if (holdTimer !== null) clearTimeout(holdTimer)
		holdTimer = null
		holdPath = null
	}

	function handleRecentClick(path: string): void {
		// 刚触发过长按删除：这次点击不再当选中处理。
		if (suppressClickPath === path) return
		selectedPath = path
	}

	async function loadRoot(): Promise<void> {
		loadingRoot = true
		errorText = null
		try {
			const res = await harnessDirs()
			selectedPath = initialPath || res.path
			rootNode = {
				id: res.path,
				// 根段显示 `~`：真实 home 路径很长，逐级路径行里放全名会被截断；
				// 底部路径条仍然给完整路径。
				label: res.path === res.home ? '~' : res.path,
				children: toNodes(res.dirs),
			}
		} catch (error) {
			errorText = error instanceof Error ? error.message : String(error)
		} finally {
			loadingRoot = false
		}
	}

	function toNodes(entries: HarnessDirEntry[]): PanelTreeNode[] {
		return entries.map((entry) => ({
			id: entry.path,
			label: entry.name,
			hasChildren: entry.has_children,
		}))
	}

	async function loadChildren(node: PanelTreeNode): Promise<PanelTreeNode[]> {
		try {
			const res = await harnessDirs(node.id)
			return toNodes(res.dirs)
		} catch (error) {
			errorText = error instanceof Error ? error.message : String(error)
			return []
		}
	}

	function handlePick(node: PanelTreeNode): void {
		selectedPath = node.id
	}

	async function confirmSelection(): Promise<void> {
		if (!selectedPath) return
		const path = selectedPath
		try {
			// 确认即抬到列表顶部；前端先乐观更新，服务端为准。
			recents = await harnessRememberRecentDir(path)
		} catch {
			recents = [path, ...recents.filter((item) => item !== path)].slice(0, RECENT_LIMIT)
		}
		onConfirm(path)
		close()
	}
</script>

<div class="flex min-h-0 min-w-0 flex-1 flex-col" data-testid="harness-dir-tree">
	{#if loadingRoot}
		<div class="flex items-center justify-center gap-2 py-12 text-xs text-muted-foreground">
			<Icon name="loader-circle" size={14} class="animate-spin" />
			<span>{t('harness.sessions.create.loading_dirs')}</span>
		</div>
	{:else if errorText && !rootNode}
		<div class="px-3 py-6 text-center text-xs text-destructive">{errorText}</div>
	{:else if rootNode}
		<div
			class="min-h-0 flex-1 overflow-y-auto overscroll-contain px-3 py-2 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
		>
			<!-- 上块：确认过的目录，长按可删除 -->
			{#if recents.length > 0}
				<section class="pb-3" data-testid="harness-dir-recent">
					<p class="mb-1.5 px-0.5 text-xs text-muted-foreground">
						{t('harness.sessions.create.recent_dirs')}
					</p>
					<div class="flex flex-wrap gap-1.5">
						{#each recents as path (path)}
							{@const phase = deletePhase[path]}
							<div
								class="relative"
								in:scale={{ duration: 140, start: 0.6 }}
								out:fade={{ duration: 140 }}
							>
								<button
									type="button"
									class="relative inline-flex min-h-8 max-w-full select-none items-center overflow-hidden rounded-md border border-border bg-card px-2 py-1 text-xs transition-colors hover:bg-muted active:bg-muted {selectedPath ===
									path && !phase
										? 'border-accent-text bg-accent-text/15'
										: ''}"
									title={phase ? undefined : path}
									data-testid="harness-dir-recent-item"
									onpointerdown={() => startHold(path)}
									onpointerup={cancelHold}
									onpointercancel={cancelHold}
									onpointerleave={cancelHold}
									oncontextmenu={(event) => {
										// 长按进行中别弹出系统的长按菜单/选词手柄。
										if (phase) event.preventDefault()
									}}
									onclick={() => handleRecentClick(path)}
								>
									{#if phase === 'holding'}
										<!-- 长按进度：填充从左到右长满（HOLD_MS）；松手即回弹消失。 -->
										<span
											class="recent-hold absolute inset-0"
											style:animation-duration="{HOLD_MS}ms"
											aria-hidden="true"
										></span>
									{/if}
									<span class="relative inline-flex items-center gap-1.5">
										{#if phase === 'deleting'}
											<Spinner size={12} class="animate-spin" />
										{:else if phase === 'done'}
											<span class="inline-flex" in:scale={{ duration: 160, start: 0.4 }}>
												<Icon name="check" size={12} />
											</span>
										{/if}
										<span class="max-w-36 truncate">{lastSegment(path)}</span>
									</span>
								</button>
							</div>
						{/each}
					</div>
				</section>
				<div class="mb-3 border-t border-border" aria-hidden="true"></div>
			{/if}

			<!-- 下块：目录树面板栈 -->
			<PanelTree
				root={rootNode}
				{loadChildren}
				activePath={selectedPath}
				leafLabel={t('harness.sessions.create.no_subdirs')}
				onpick={handlePick}
				testid="harness-dir-panel-tree"
			/>
		</div>
	{/if}

	<div class="flex min-w-0 shrink-0 items-end justify-between gap-3 border-t border-border px-3 py-2.5">
		<!-- 完整路径：只在斜杠处换行（wbr），整条路径完整显示。 -->
		<span class="min-w-0 flex-1 font-mono text-xs leading-snug text-muted-foreground">
			{#each selectedPath.split('/') as part, i (i)}{#if i > 0}{'/'}<wbr />{/if}<span class="whitespace-nowrap">{part}</span>{/each}
		</span>
		<Button
			class="shrink-0"
			size="sm"
			disabled={!selectedPath}
			onclick={confirmSelection}
			data-testid="harness-create-confirm"
		>
			{t('common.confirm')}
		</Button>
	</div>
</div>

<style>
	/* 长按进度：填充从左到右长满，松手时随节点一起消失。 */
	.recent-hold {
		background: color-mix(in oklab, var(--destructive) 18%, transparent);
		transform-origin: left center;
		animation-name: recent-hold-wipe;
		animation-timing-function: linear;
		animation-fill-mode: both;
		pointer-events: none;
	}
	@keyframes recent-hold-wipe {
		from {
			transform: scaleX(0);
		}
		to {
			transform: scaleX(1);
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.recent-hold {
			animation: none;
			opacity: 0.55;
		}
	}
</style>
