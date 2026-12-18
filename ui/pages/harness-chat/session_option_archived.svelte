<script lang="ts">
	// 归档会话选项：不进入聊天视图；结构仿照正常会话选项。
	// 单行：名称 + 时间贴右；hover / 聚焦时恢复按钮出现，时间淡出让位。
	// 第二行只留给标签（后续接入 git 信息），没有标签时不占高度。归档会话不带 pin。
	// 归档选项的样式会单独演化，所以与正常选项拆成两个组件。
	import { Tween, prefersReducedMotion } from 'svelte/motion'
	import { onMount } from 'svelte'
	import { cubicOut } from 'svelte/easing'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { Icon } from '$ui/icon/index.js'
	import * as Sidebar from '$kit/sidebar/index.js'
	import { harnessSessionState } from './session_state.svelte.js'
	import { formatSessionAge } from './view_model.js'
	import SessionTreeLabel from './session_tree_label.svelte'
	import type { HarnessSessionSummary } from '$api'

	let { session, delay = 0 }: { session: HarnessSessionSummary; delay?: number } = $props()

	const displayTitle = $derived(
		session.title ?? formatKey('harness.sessions.untitled', { id: session.session_id }),
	)
	const timeText = $derived(formatSessionAge(session.last_active_at))

	let hovered = $state(false)
	let focused = $state(false)
	const expanded = $derived(hovered || focused)
	// 时间淡出与按钮出现共用同一个补间，和正常选项的 hover 让位一致。
	const reveal = new Tween(0, { duration: 150, easing: cubicOut })

	$effect(() => {
		void reveal.set(expanded ? 1 : 0, { duration: prefersReducedMotion.current ? 0 : 150 })
	})

	// 入场队列：行从下方升起，延迟由列表行序决定。
	const enter = new Tween(0, { duration: 220 })
	onMount(() => {
		void enter.set(1, { delay })
	})
</script>

<Sidebar.MenuItem class="harness-row">
	<div
		role="group"
		class="relative flex min-h-9 items-center gap-2 rounded-md py-1 transition-colors select-none hover:bg-sidebar-accent/60"
		style:opacity={enter.current}
		style:transform={`translateY(${(1 - enter.current) * 8}px)`}
		onpointerenter={() => (hovered = true)}
		onpointerleave={() => (hovered = false)}
		onfocusin={() => (focused = true)}
		onfocusout={(event) => {
			if (!event.currentTarget.contains(event.relatedTarget as Node | null)) focused = false
		}}
	>
		<span class="flex min-w-0 flex-1 flex-col gap-0.5">
			<!-- 名称行：时间贴右；展开时时间让位给恢复按钮。 -->
			<span class="relative flex w-full min-w-0 items-center gap-1.5">
				<span class="min-w-0 flex-1 truncate pr-8 pl-2.5 text-[0.8125rem] leading-snug">
					{displayTitle}
				</span>
				{#if timeText}
					<span class="mr-2.5 flex shrink-0 items-center" style:opacity={1 - reveal.current}>
						<SessionTreeLabel text={timeText} class="tabular-nums" />
					</span>
				{/if}
			</span>
			<!-- 标签行：仅在有标签时渲染（git 信息接入后），左侧标签、时间贴右。 -->
		</span>
		<Sidebar.MenuAction
			aria-label={t('harness.sessions.actions.restore')}
			onclick={() => void harnessSessionState.unarchive(session.session_id)}
			class="right-1.5"
			data-testid="harness-session-restore"
		>
			<span class="flex items-center justify-center" style:opacity={reveal.current}>
				<Icon name="inbox-arrow-down" size={14} />
			</span>
		</Sidebar.MenuAction>
	</div>
</Sidebar.MenuItem>
