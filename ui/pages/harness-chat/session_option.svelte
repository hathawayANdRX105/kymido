<script lang="ts">
	// 正常会话选项。结构分三层，样式按层归属：
	//   1. 行层：状态点阵（左）+ 名称/标签列（中）+ 设置按钮（右）
	//   2. 抽屉层：设置按钮展开的操作按钮组
	//   3. 重命名层：抽屉下方的内联输入面板
	//
	// 名称永远只占一行并省略；标签行只在有内容时渲染：
	//   - 未置顶：时间与名称同行，贴在右侧；
	//   - 已置顶：置顶图标与时间单独一行，时间贴右。
	// 设置按钮在 hover / focus / 选中时出现，按钮出现时时间让位。
	import { onMount } from 'svelte'
	import { Tween } from 'svelte/motion'
	import { slide } from 'svelte/transition'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { Icon } from '$ui/icon/index.js'
	import { Spinner } from '$ui/icon/animated/spinner/index.js'
	import { Button } from '$kit/button/index.js'
	import { Input } from '$kit/input/index.js'
	import * as Sidebar from '$kit/sidebar/index.js'
	import { ActionIcon } from '$kit/action-icon/index.js'
	import { StateMatrix, type MatrixEffect } from '$kit/dot-matrix/index.js'
	import { harnessSessionState } from './session_state.svelte.js'
	import { harnessChatStore } from './hooks.svelte.js'
	import { sessionMatrixEffect } from './session_matrix.js'
	import { formatSessionAge } from './view_model.js'
	import SessionTreeLabel from './session_tree_label.svelte'
	import type { HarnessSessionSummary } from '$api'

	// ── props ───────────────────────────────────────────────
	let {
		session,
		selected,
		expanded,
		ontoggle,
		onselect,
		delay = 0,
	}: {
		session: HarnessSessionSummary
		selected: boolean
		expanded: boolean
		ontoggle: () => void
		onselect: (session: HarnessSessionSummary) => void
		/// 入场队列的延迟（毫秒），由列表行序决定。
		delay?: number
	} = $props()

	// ── 入场队列 ───────────────────────────────────────────
	/// 行从下方升起；延迟由列表行序决定，形成依次出现的队列。
	const enter = new Tween(0, { duration: 220 })
	onMount(() => {
		void enter.set(1, { delay })
	})

	// ── 展示数据 ────────────────────────────────────────────
	const displayTitle = $derived(
		session.title ?? formatKey('harness.sessions.untitled', { id: session.session_id }),
	)
	const timeText = $derived(formatSessionAge(session.last_active_at))

	/// 会话状态 → 点阵状态（与聊天室头行共用 sessionMatrixEffect）：
	/// 运行中跟实时阶段（thinking/writing/coding/syncing），阻塞 searching，
	/// 完成 done，失败 error，空闲/取消 idle；归档行不渲染点阵。
	const matrix = $derived.by((): { effect: MatrixEffect; active: boolean } => {
		const effect = sessionMatrixEffect(
			session.status,
			harnessChatStore.phases[session.session_id] ?? null,
		)
		return { effect, active: effect !== 'idle' }
	})

	// ── 交互状态 ────────────────────────────────────────────
	/// 长按：移动端用计时器展开抽屉，按下后位移超过 8px 视为滚动并取消。
	let pressTimer: ReturnType<typeof setTimeout> | null = null
	let pressOrigin: { x: number; y: number } | null = null
	/// 长按触发后抑制紧随的 click，避免松手时把面板重置掉。
	let suppressClick = false
	let renaming = $state(false)
	let renameTitle = $state('')

	// ── 长按处理 ────────────────────────────────────────────
	function startLongPress(event: PointerEvent): void {
		if (event.pointerType !== 'touch') return
		cancelLongPress()
		pressOrigin = { x: event.clientX, y: event.clientY }
		pressTimer = setTimeout(() => {
			ontoggle()
			pressTimer = null
			suppressClick = true
		}, 400)
	}

	function moveLongPress(event: PointerEvent): void {
		if (pressTimer === null || pressOrigin === null) return
		if (Math.hypot(event.clientX - pressOrigin.x, event.clientY - pressOrigin.y) > 8) cancelLongPress()
	}

	function cancelLongPress(): void {
		pressOrigin = null
		if (pressTimer === null) return
		clearTimeout(pressTimer)
		pressTimer = null
	}

	// ── 重命名处理 ──────────────────────────────────────────
	function startRename(): void {
		renameTitle = session.title ?? ''
		renaming = true
	}

	async function submitRename(): Promise<void> {
		const title = renameTitle.trim()
		if (!title) return
		await harnessSessionState.rename(session.session_id, title)
		renaming = false
	}

	// ── 点击处理 ────────────────────────────────────────────
	function handleClick(): void {
		if (suppressClick) {
			suppressClick = false
			return
		}
		onselect(session)
	}
</script>

<!-- 行层：整行是一个按钮，外层卡片负责圆角与展开背景。 -->
<Sidebar.MenuItem class="harness-row">
	<div
		class="overflow-hidden rounded-md {expanded ? 'bg-sidebar-accent/50' : ''}"
		style:opacity={enter.current}
		style:transform={`translateY(${(1 - enter.current) * 8}px)`}
	>
		<div class="relative">
			<Sidebar.MenuButton
				isActive={selected}
				class={[
					// 行容器：左右 padding 归零，横向间距由内部元素自己控制。
					'relative h-auto min-h-9 items-center gap-2 px-0 py-1 pr-0 group-has-data-[sidebar=menu-action]/menu-item:pr-0 select-none',
					expanded ? 'rounded-b-none hover:bg-transparent' : '',
					// 选中态：左侧竖线，固定主色（白色）。
					selected
						? 'before:absolute before:inset-y-1.5 before:left-0 before:w-0.5 before:rounded-full before:bg-primary'
						: '',
				].join(' ')}
				onclick={handleClick}
				data-testid="harness-session-row"
				onpointerdown={startLongPress}
				onpointermove={moveLongPress}
				onpointerup={cancelLongPress}
				onpointerleave={cancelLongPress}
				onpointercancel={cancelLongPress}
				oncontextmenu={(event) => {
					if (suppressClick) event.preventDefault()
				}}
			>
				<!-- 中列：名称一行 + 标签行（可选）。状态点阵内联在名称行首，与文字同行同高。 -->
				<span class="flex min-w-0 flex-1 flex-col gap-0.5">
					<!-- 名称行：状态点阵 + 单行省略标题；未置顶时时间贴在右侧。 -->
					<span class="relative flex w-full min-w-0 items-center gap-1.5">
						<span class="ml-1 flex shrink-0 items-center">
							<StateMatrix
								kind={matrix.effect}
								active={matrix.active}
								size={20}
								speed={1.1}
								label={t(`harness.sessions.status.${session.status}`)}
							/>
						</span>
						<!-- 点阵内联在名称行首，随行的 items-center 与文字同行中。 -->
						<span
							class="min-w-0 flex-1 truncate pr-8 text-[0.8125rem] leading-snug {session.status ===
							'running'
								? 'title-shimmer'
								: ''}"
						>
							{displayTitle}
						</span>
						{#if !session.pinned && timeText}
							<SessionTreeLabel
								text={timeText}
								class="mr-2.5 shrink-0 tabular-nums {selected || expanded
									? 'opacity-0'
									: 'group-hover/menu-item:opacity-0 group-focus-within/menu-item:opacity-0'}"
							/>
						{/if}
					</span>

					<!-- 标签行：置顶时单独成行，时间仍然贴右。 -->
					{#if session.pinned}
						<span class="flex w-full min-w-0 items-center gap-1.5">
							<SessionTreeLabel icon="brand-pinboard" />
							{#if timeText}
								<SessionTreeLabel text={timeText} class="ml-auto mr-2.5 tabular-nums {selected || expanded ? 'opacity-0' : 'group-hover/menu-item:opacity-0 group-focus-within/menu-item:opacity-0'}" />
							{/if}
						</span>
					{/if}
				</span>
			</Sidebar.MenuButton>

			<!-- 右列：设置按钮，hover / focus / 选中时出现。 -->
			<Sidebar.MenuAction
				aria-label={t('harness.sessions.actions.more')}
				aria-expanded={expanded}
				onclick={ontoggle}
				class="top-1/2 right-1.5 -translate-y-1/2 peer-data-[size=default]/menu-button:top-1/2 opacity-0 transition-opacity duration-150 group-hover/menu-item:opacity-100 focus-visible:opacity-100 peer-data-active/menu-button:opacity-100 aria-expanded:opacity-100!"
				data-testid="harness-session-settings"
			>
				<Icon name={expanded ? 'brand-openlayers' : 'stack-2'} size={14} />
			</Sidebar.MenuAction>
		</div>

		<!-- 抽屉层：设置按钮展开的操作按钮组。 -->
		{#if expanded}
			<div
				class="border-t border-sidebar-border/60 p-1"
				transition:slide={{ duration: 200 }}
				data-testid="harness-session-actions"
			>
				<div class="flex items-center gap-1">
					<!-- 置顶 / 取消置顶 -->
					<ActionIcon
						class="h-7 flex-1 justify-center"
						action={() =>
							session.pinned
								? harnessSessionState.unpin(session.session_id)
								: harnessSessionState.pin(session.session_id)}
						ariaLabel={session.pinned
							? t('harness.sessions.actions.unpin')
							: t('harness.sessions.actions.pin')}
					>
						{#snippet idle()}
							<Icon name="brand-pinboard" size={14} />
						{/snippet}
					</ActionIcon>

					<!-- 重命名：打开下方的内联面板 -->
					<ActionIcon
						class="h-7 flex-1 justify-center"
						action={startRename}
						ariaLabel={t('harness.sessions.actions.rename')}
					>
						{#snippet idle()}
							<Icon name="pen-line" size={14} />
						{/snippet}
					</ActionIcon>

					<!-- 分叉：在当前 head 处复制成新会话 -->
					<ActionIcon
						class="h-7 flex-1 justify-center"
						action={async () => {
							await harnessSessionState.fork(session.session_id)
							ontoggle()
						}}
						ariaLabel={t('harness.sessions.actions.fork')}
					>
						{#snippet loading()}
							<Spinner size={14} class="animate-spin" />
						{/snippet}
						{#snippet idle()}
							<Icon name="split" size={14} />
						{/snippet}
					</ActionIcon>

					<!-- 归档 -->
					<ActionIcon
						class="h-7 flex-1 justify-center"
						action={async () => {
							await harnessSessionState.archive(session.session_id)
							ontoggle()
						}}
						ariaLabel={t('harness.sessions.actions.archive')}
					>
						{#snippet idle()}
							<Icon name="inbox-arrow-up" size={14} />
						{/snippet}
					</ActionIcon>
				</div>
			</div>
		{/if}

		<!-- 重命名层：与选项同宽，出现在抽屉下方。 -->
		{#if renaming}
			<div class="flex items-center gap-1 border-t border-sidebar-border/60 p-1">
				<Input bind:value={renameTitle} class="h-7 min-w-0 flex-1 text-xs" />
				<Button
					size="sm"
					variant="ghost"
					class="h-7 px-2 text-xs"
					onclick={() => (renaming = false)}
				>
					{t('common.cancel')}
				</Button>
				<Button size="sm" class="h-7 px-2 text-xs" onclick={() => void submitRename()}>
					{t('common.save')}
				</Button>
			</div>
		{/if}
	</div>
</Sidebar.MenuItem>

<style>
	/* 运行中的会话标题：一条高光从左到右扫过整行文字（暗色主题用白、浅色用黑，
	   颜色取 currentColor 与透明混合，两套主题都成立）。 */
	.title-shimmer {
		background-image: linear-gradient(
			100deg,
			color-mix(in oklab, currentColor 55%, transparent) 0%,
			color-mix(in oklab, currentColor 55%, transparent) 38%,
			currentColor 50%,
			color-mix(in oklab, currentColor 55%, transparent) 62%,
			color-mix(in oklab, currentColor 55%, transparent) 100%
		);
		background-size: 250% 100%;
		background-clip: text;
		-webkit-background-clip: text;
		color: transparent;
		animation: title-shimmer 2.4s linear infinite;
	}
	@keyframes title-shimmer {
		from {
			background-position: 120% 0;
		}
		to {
			background-position: -120% 0;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.title-shimmer {
			animation: none;
			background-image: none;
			color: inherit;
		}
	}
</style>
