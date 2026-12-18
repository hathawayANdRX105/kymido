<script lang="ts">
	// 别名路由编辑器：分层方式全局唯一，同层选择策略由每一层各自持有。
	import { prefersReducedMotion } from 'svelte/motion'
	import { tick } from 'svelte'
	import { MediaQuery } from 'svelte/reactivity'
	import { fade, slide } from 'svelte/transition'
	import { cubicOut } from 'svelte/easing'
	import { FormPanel } from '$kit/form-panel/index.js'
	import * as Field from '$kit/field/index.js'
	import { Counter } from '$kit/counter/index.js'
	import { Button } from '$kit/button/index.js'
	import {
		EditorBeam,
		editorFocusClass,
		editorHoverClass,
		editorGrowClass,
		editorReducedFocusClass,
		editorSelectedClass,
	} from '$kit/beam/index.js'
	import { ChoiceButton } from '$kit/form/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { RailComboSelector } from '$kit/rail-combo-selector/index.js'
	import { Tag } from '$kit/tag/index.js'
	import { CopyButton, DeleteButton } from '$kit/action-icon/index.js'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import type {
		AliasLayerStrategy,
		AliasRoute,
		AliasRouteSelector,
		AliasRouteTier,
		AliasRouting,
		ChannelDto,
	} from '$api'
	import {
		availableModels,
		changeLayerStrategy,
		createRoutingTier,
		moveRoutingRoute,
		orderTiersByDisplay,
		removeTierById,
		routeIdentity,
	} from './routing_model.js'
import { cn } from '$helper/utils.js'

	// ── Props 与交互状态 ──
	let { routing = $bindable(), channels, disabled = false, aliasName = '' }: { routing: AliasRouting; channels: ChannelDto[]; disabled?: boolean; aliasName?: string } = $props()
let dragged = $state<{ tier: string; route: string } | null>(null)
let draggedTier = $state<string | null>(null)
let dropTarget = $state<string | null>(null)
let tierDrop = $state<{ id: string; position: 'before' | 'after' } | null>(null)
// 模型拖拽的插入位置：目标层 + 插到哪条路由之前（null = 末尾）。
let routeDrop = $state<{ tier: string; before: string | null } | null>(null)
let collapsedTiers = $state<Record<string, boolean>>({})
// 层设置同时只展开一处。
let settingsTier = $state<string | null>(null)
// 展开操作动作的调度模型卡片：同一时间只允许一张。
let openRoute = $state<string | null>(null)
let priorityAttempt = $state<{ tierId: string; value: number } | null>(null)
const priorityPresets = [0, 1, 2, 3, 4] as const
// 宽屏是多列网格，插入提示走左右；手机单列走上下。
const wide = new MediaQuery('(min-width: 768px)')

let hoveredTier = $state<string | null>(null)
let rootEl: HTMLElement | null = $state(null)
let treeCenterX = $state<number | null>(null)

	// ── 展示派生与选项映射 ──
const optionButtonClass = (selected: boolean) =>
	cn(
		'min-w-0 gap-1.5 text-xs focus-visible:ring-0 outline-none',
		editorGrowClass,
		editorFocusClass,
		editorReducedFocusClass,
		selected && cn(editorSelectedClass, 'bg-muted text-foreground'),
		!selected && cn(editorHoverClass, 'border-transparent text-muted-foreground hover:bg-muted/50 hover:text-foreground')
	)
// 同层四策略：p2c 按质量择优、权重随机、续转轮询、从上到下的顺序。
const selectorOptions = () =>
	[
		{ value: 'p2c', label: t('relay.aliases.routing.p2c'), hint: t('relay.aliases.routing.p2c_desc') },
		{ value: 'weighted_random', label: t('relay.aliases.routing.weighted_random'), hint: t('relay.aliases.routing.weighted_random_desc') },
		{ value: 'round_robin', label: t('relay.aliases.routing.round_robin'), hint: t('relay.aliases.routing.round_robin_desc') },
		{ value: 'sequential', label: t('relay.aliases.routing.sequential'), hint: t('relay.aliases.routing.sequential_desc') },
	] as const
const selectorLabel = (selector: AliasRouteSelector): string =>
	selectorOptions().find((option) => option.value === selector)?.label ?? t('relay.aliases.routing.p2c')
// 层边界与同层策略共用一个调色板，五个色相互不重复：
// 状态点色板：六个位置（两个层边界 + 四个同层策略）各占一色，互不重复。
// 色源全部是主题语义色；常量集中在数组里，Dots 段的测试静态断言唯一性。
const TIER_BOUND_DOTS = ['bg-accent-blue', 'bg-chart-3'] as const
const SELECTOR_DOTS = ['bg-success', 'bg-muted-foreground/60', 'bg-latency-orange', 'bg-chart-5'] as const
const selectorDot = (selector: AliasRouteSelector): string => {
	const order: AliasRouteSelector[] = ['p2c', 'weighted_random', 'round_robin', 'sequential']
	return SELECTOR_DOTS[order.indexOf(selector)] ?? SELECTOR_DOTS[0]!
}
const tierBoundDot = (strategy: AliasLayerStrategy): string =>
	strategy === 'priority' ? TIER_BOUND_DOTS[0]! : TIER_BOUND_DOTS[1]!
const routeCount = $derived(routing.tiers.reduce((sum, tier) => sum + tier.routes.length, 0))

const strategyInputLabel = $derived(routing.strategy === 'priority' ? t('relay.aliases.routing.priority_label') : t('relay.aliases.routing.context_label'))

// 展示顺序即优先级顺序：从左到右、从上到下按正常网格排布。
const orderedTiers = $derived(orderTiersByDisplay(routing))
	const CHANNEL_ICON_BY_TYPE: Record<string, string> = {
		openai: 'cpu',
		openai_responses: 'cpu',
		anthropic: 'sparkles',
		gemini: 'network',
		google: 'network',
		azure: 'box',
	}
const modelGroupsFor = (tier: AliasRouteTier) => {
	const selectedRoutes = new Set(tier.routes.map(routeIdentity))
	return channels.map((channel) => ({
		value: channel.key,
		label: channel.name,
		shortLabel: channel.name.slice(0, 2).toUpperCase(),
		icon: CHANNEL_ICON_BY_TYPE[channel.channel_type.toLowerCase().replaceAll('-', '_')] ?? 'server',
		options: availableModels(channel).map((model) => ({
			value: routeIdentity({ channel_key: channel.key, upstream_model: model }),
			label: model,
			detail: channel.name,
			disabled: selectedRoutes.has(routeIdentity({ channel_key: channel.key, upstream_model: model })),
		})),
	}))
}

	// ── 分层与路由动作 ──
	function changeStrategy(value: string) {
		if (value !== 'priority' && value !== 'context') return
		changeLayerStrategy(routing, value as AliasLayerStrategy)
	}

	function setTierSelector(tier: AliasRouteTier, value: string) {
		if (value !== 'p2c' && value !== 'weighted_random' && value !== 'round_robin' && value !== 'sequential') return
		tier.selector = value as AliasRouteSelector
	}


	// 新层要落在展示顺序的最后（priority 降序 / context 窗口升序）：
	// priority 策略下分配「现有最小值 - 1」，下溢时取未占用的最小非负数。
	function pushBottomPriority(tier: AliasRouteTier): void {
		if (routing.strategy !== 'priority' || routing.tiers.length === 0) return
		const used = routing.tiers.map((item) => item.priority)
		const minimum = Math.min(...used)
		tier.priority = minimum > 0 ? minimum - 1 : (Array.from({ length: minimum + 2 }, (_, i) => i).find((value) => !used.includes(value)) ?? 0)
	}

	function addTierWith(selector: AliasRouteSelector) {
		const tier = createRoutingTier(routing, crypto.randomUUID())
		if (!tier) return
		tier.selector = selector
		pushBottomPriority(tier)
		routing.tiers.push(tier)
	}

	function addTier(atIndex?: number) {
		const tier = createRoutingTier(routing, crypto.randomUUID())
		if (!tier) return
		pushBottomPriority(tier)
		if (atIndex === undefined || atIndex >= routing.tiers.length) routing.tiers.push(tier)
		else routing.tiers.splice(atIndex, 0, tier)
	}

	function removeTier(id: string) {
		if (!removeTierById(routing, id)) return
		if (settingsTier === id) settingsTier = null
		delete collapsedTiers[id]
	}

	function toggleRoute(tierId: string, value: string) {
		const tier = routing.tiers.find((item) => item.id === tierId)
		if (!tier) return
		if (tier.routes.some((route) => routeIdentity(route) === value)) {
			tier.routes = tier.routes.filter((route) => routeIdentity(route) !== value)
			return
		}
		const [channel_key, upstream_model] = JSON.parse(value) as [string, string]
		tier.routes.push({ channel_key, upstream_model, weight: 1 })
	}

	function moveRoute(sourceId: string, routeId: string, targetId: string, before?: string) {
		if (disabled) return
		moveRoutingRoute(routing, sourceId, routeId, targetId, before ?? null)
	}

	// ── 拖放与排序 ──
	function startRouteDrag(event: DragEvent, tierId: string, route: AliasRoute): void {
		event.stopPropagation()
		dragged = { tier: tierId, route: routeIdentity(route) }
		routeDrop = null
		event.dataTransfer?.setData('text/plain', routeIdentity(route))
		if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move'
	}

	function finishRouteDrag(): void {
		dragged = null
		dropTarget = null
		routeDrop = null
	}

	function drop(event: DragEvent, tier: string, before?: string) {
		event.preventDefault()
		event.stopPropagation()
		if (draggedTier) reorderTier(draggedTier, tierDrop?.id ?? tier, tierDrop?.position ?? 'after')
		else if (dragged) {
			const target = routeDrop?.tier === tier ? routeDrop : { tier, before: before ?? null }
			moveRoute(dragged.tier, dragged.route, target.tier, target.before ?? undefined)
		}
		dragged = null
		draggedTier = null
		dropTarget = null
		tierDrop = null
		routeDrop = null
		openRoute = null
	}

	function overRoute(event: DragEvent, tier: AliasRouteTier, routeOrder: readonly AliasRoute[], routeIndex: number): void {
		if (!dragged) return
		event.preventDefault()
		event.stopPropagation()
		// 卡片横向流式排布：按鼠标相对卡片中线的 X 判定插入方向。
		const rect = (event.currentTarget as HTMLElement).getBoundingClientRect()
		const after = event.clientX > rect.left + rect.width / 2
		const current = routeOrder[routeIndex]
		const next = routeOrder[routeIndex + 1]
		if (!current) return
		routeDrop = {
			tier: tier.id,
			before: after ? (next ? routeIdentity(next) : null) : routeIdentity(current),
		}
		dropTarget = tier.id
	}

	function overList(event: DragEvent, tier: AliasRouteTier): void {
		if (!dragged) return
		event.preventDefault()
		event.stopPropagation()
		if (routeDrop?.tier !== tier.id) routeDrop = { tier: tier.id, before: null }
		dropTarget = tier.id
	}

	// 面板级 dragover：按鼠标与卡片中心的相对位置决定插到首张之前还是末尾。
	function overTier(event: DragEvent, tier: AliasRouteTier): void {
		if (!dragged) return
		event.preventDefault()
		const panel = event.currentTarget as HTMLElement
		const next = [...panel.querySelectorAll<HTMLElement>('li[data-route]')].find((card) => {
			const rect = card.getBoundingClientRect()
			return event.clientY < rect.top + rect.height / 2
		})
		routeDrop = { tier: tier.id, before: next?.dataset.route ?? null }
		dropTarget = tier.id
	}

	// 层排序后按当前策略重新分配原有边界值：优先级降序，上下文升序且 0 为后备。
	function reorderTier(sourceId: string, targetId: string, position: 'before' | 'after') {
		if (disabled || sourceId === targetId) return
		const ordered = orderedTiers.map((tier) => tier.id)
		const from = ordered.indexOf(sourceId)
		const target = ordered.indexOf(targetId)
		if (from < 0 || target < 0) return
		const bounds = orderedTiers.map((tier) => (routing.strategy === 'priority' ? tier.priority : tier.context_window))
		bounds.sort((a, b) =>
			routing.strategy === 'priority'
				? b - a
				: (a || Number.MAX_SAFE_INTEGER) - (b || Number.MAX_SAFE_INTEGER)
		)
		const [moved] = ordered.splice(from, 1)
		let insertAt = position === 'before' ? target : target + 1
		if (from < insertAt) insertAt -= 1
		ordered.splice(insertAt, 0, moved)
		const byId = new Map(routing.tiers.map((tier) => [tier.id, tier]))
		routing.tiers = ordered.map((id) => byId.get(id)!)
		routing.tiers.forEach((tier, index) => {
			if (routing.strategy === 'priority') tier.priority = bounds[index]
			else tier.context_window = bounds[index]
		})
	}

	// ── 折叠、层设置与优先级校验 ──
	function toggleTier(id: string) {
		collapsedTiers[id] = !collapsedTiers[id]
	}

	// 状态点按钮与层头同为触发器：折叠中的层先展开再显示设置，展开层则直接开合设置。
	function toggleSettings(id: string) {
		if (collapsedTiers[id]) {
			collapsedTiers[id] = false
			settingsTier = id
			return
		}
		settingsTier = settingsTier === id ? null : id
	}

	function validateTierPriority(tierId: string, value: number): boolean {
		if (!Number.isSafeInteger(value) || value < 0 || value > 4_294_967_295) return false
		const duplicate = routing.tiers.some((tier) => tier.id !== tierId && tier.priority === value)
		if (duplicate) {
			priorityAttempt = { tierId, value }
			return false
		}
		if (priorityAttempt?.tierId === tierId) priorityAttempt = null
		return true
	}

	function setPriorityPreset(tier: AliasRouteTier, value: number): void {
		if (!validateTierPriority(tier.id, value)) return
		tier.priority = value
	}

	function priorityWarning(tier: AliasRouteTier): string | null {
		if (routing.strategy !== 'priority') return null
		if (priorityAttempt?.tierId === tier.id)
			return formatKey('relay.aliases.routing.priority_duplicate', { value: priorityAttempt.value })
		const duplicate = routing.tiers.find((other) => other.id !== tier.id && other.priority === tier.priority)
		return duplicate
			? formatKey('relay.aliases.routing.priority_duplicate', { value: tier.priority })
			: null
	}

	function priorityPresetTaken(tier: AliasRouteTier, value: number): boolean {
		return routing.tiers.some((other) => other.id !== tier.id && other.priority === value)
	}


</script>

<FormPanel id="alias-routing" data-dialog-section title={t('relay.aliases.routing.title')}>
	<!-- 全局分层策略：优先级或上下文窗口。 -->
	<Field.Field>
		<div class="flex flex-wrap items-center gap-2">
			<Field.Description class="text-xs">{t('relay.aliases.routing.strategy_desc')}</Field.Description>
			<div class="flex flex-wrap items-center gap-1.5" role="group" aria-label={t('relay.aliases.routing.strategy_desc')}>
				{#each [{ value: 'priority', label: t('relay.aliases.routing.priority') }, { value: 'context', label: t('relay.aliases.routing.context') }] as option (option.value)}
					<ChoiceButton
						label={option.label}
						selected={routing.strategy === option.value}
						onclick={() => changeStrategy(option.value)}
						{disabled}
					/>
				{/each}
			</div>
		</div>
	</Field.Field>
	<div class="@container">
		<div class="mb-4 flex min-h-6 items-center gap-3">
			<span class="min-w-0 truncate text-xs font-medium" title={aliasName || t('relay.aliases.routing.title')}>{aliasName || t('relay.aliases.routing.title')}</span>
		</div>
		<div class="grid grid-cols-1 items-start gap-x-8 gap-y-3 @min-[38rem]:grid-cols-2 @min-[60rem]:grid-cols-3" data-testid="alias-route-tiers">
		<!-- 分层卡片：头部触发器、层设置与当前层路由列表。 -->
		{#each orderedTiers as tier, tierIndex (tier.id)}
			<!-- 拖放之外提供上下排序按钮，触屏和键盘可完成相同操作。 -->
			<!-- svelte-ignore a11y_no_static_element_interactions -->
			<div class="relative">
			<div class={cn('tier-panel group/tier relative overflow-visible rounded-xl border transition-colors', dragged && routeDrop?.tier === tier.id ? 'border-transparent' : 'border-solid', dropTarget === tier.id && 'bg-accent/30', dropTarget === tier.id && !dragged && 'border-primary', !dragged && hoveredTier === tier.id && 'border-line-layout/80 bg-accent/10')} data-tier={tier.id} onmouseenter={() => (hoveredTier = tier.id)} onmouseleave={() => { if (hoveredTier === tier.id) hoveredTier = null }} ondragover={(event) => { if (draggedTier) { event.preventDefault(); const rect = (event.currentTarget as HTMLElement).getBoundingClientRect(); tierDrop = { id: tier.id, position: wide.current ? (event.clientX > rect.left + rect.width / 2 ? 'after' : 'before') : (event.clientY > rect.top + rect.height / 2 ? 'after' : 'before') } } else if (dragged) overTier(event, tier) }} ondrop={(event) => drop(event, tier.id)}>
				{#if tierDrop?.id === tier.id}
					<div class={cn('bg-primary pointer-events-none absolute z-10', wide.current ? cn('inset-y-0 w-0.5', tierDrop.position === 'before' ? 'start-0' : 'end-0') : cn('inset-x-0 h-0.5', tierDrop.position === 'before' ? 'top-0' : 'bottom-0'))}></div>
				{/if}
				{#if dragged && routeDrop?.tier === tier.id}
					<div class="route-drop-dots pointer-events-none absolute inset-0 z-20 rounded-xl" aria-hidden="true"></div>
				{/if}
					<div data-tier-header class={cn('bg-muted/30 flex cursor-pointer flex-nowrap items-center justify-between gap-1.5 rounded-t-xl px-2 py-2.5', !collapsedTiers[tier.id] && 'border-b', collapsedTiers[tier.id] && 'rounded-b-xl')} role="button" tabindex="0" aria-expanded={!collapsedTiers[tier.id]} draggable={!disabled} ondragstart={(event) => { draggedTier = tier.id; event.dataTransfer?.setData('text/plain', tier.id); if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move' }} ondragend={() => { draggedTier = null; tierDrop = null }} onclick={(event) => { if ((event.target as HTMLElement).closest('button, input')) return; toggleTier(tier.id) }} onkeydown={(event) => { if (event.target === event.currentTarget && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); toggleTier(tier.id) } }}>
						<div class="flex min-w-0 flex-1 items-center gap-1">
							<Button variant="ghost" size="sm" class="h-auto min-w-0 shrink gap-0 p-0" aria-label={strategyInputLabel} aria-expanded={settingsTier === tier.id} onclick={() => toggleSettings(tier.id)}>
								<Tag class="max-w-full px-1.5" label={`${routing.strategy === 'priority' ? 'pri' : 'ctx'} ${routing.strategy === 'priority' ? tier.priority : tier.context_window}`.toLowerCase()} dotClass={tierBoundDot(routing.strategy)} />
						</Button>
							<Button variant="ghost" size="sm" class="h-auto min-w-0 shrink gap-0 p-0" aria-label={t('relay.aliases.routing.same_layer')} aria-expanded={settingsTier === tier.id} onclick={() => toggleSettings(tier.id)}>
								<Tag class="max-w-full px-1.5" label={selectorLabel(tier.selector)} dotClass={selectorDot(tier.selector)} />
						</Button>
					</div>
						<div class="flex shrink-0 items-center gap-0.5">
						<RailComboSelector compact anchorX={treeCenterX} groups={modelGroupsFor(tier)} label={t('relay.aliases.routing.add_model')} searchLabel={t('relay.aliases.routing.search_models')} emptyLabel={t('relay.aliases.routing.models_empty')} selectAllLabel={t('relay.aliases.routing.select_all')} clearSelectionLabel={t('relay.aliases.routing.clear_selection')} filterLabel={t('relay.aliases.routing.filter')} {disabled} onselect={(value) => toggleRoute(tier.id, value)} />
						<DeleteButton action={() => removeTier(tier.id)} label={t('relay.aliases.routing.remove_tier')} iconSize={14} size="icon-sm" disabled={disabled || routing.tiers.length === 1} />
					</div>
				</div>
				{#if !collapsedTiers[tier.id]}
				<div class="grid" transition:slide={{ duration: prefersReducedMotion.current ? 0 : 200, easing: cubicOut }}>
				<!-- 层设置：边界值、同层策略与优先级冲突提示。 -->
				{#if settingsTier === tier.id}
					<div class="bg-muted/10 space-y-4 rounded-b-xl border-t p-3" data-tier-settings={tier.id} transition:slide={{ duration: prefersReducedMotion.current ? 0 : 220, easing: cubicOut }}>
							<Field.Field class="gap-2">
								<Field.Label for={`tier-setting-${tier.id}`} class="text-xs" title={routing.strategy === 'priority' ? t('relay.aliases.routing.priority_desc') : t('relay.aliases.routing.context_desc')}>{strategyInputLabel}</Field.Label>
							{#if routing.strategy === 'priority'}
									<div class="grid grid-cols-5 gap-1" role="group" aria-label={strategyInputLabel}>
										{#each priorityPresets as preset (preset)}
											<EditorBeam enabled={!disabled} active={tier.priority === preset} class="min-w-0">
												<Button type="button" variant={tier.priority === preset ? 'outline' : 'ghost'} size="xs" class={cn(
													'w-full min-w-0 px-1 tabular-nums focus-visible:ring-0 outline-none',
													editorGrowClass,
													editorHoverClass,
													editorFocusClass,
													editorReducedFocusClass,
													tier.priority === preset && editorSelectedClass,
												)} aria-label={formatKey('relay.aliases.routing.priority_preset', { value: preset })} aria-pressed={tier.priority === preset} data-selected={tier.priority === preset} onclick={() => setPriorityPreset(tier, preset)} {disabled}>{preset}</Button>
											</EditorBeam>
										{/each}
									</div>
									<Counter id={`tier-setting-${tier.id}`} bind:value={tier.priority} min={0} max={4_294_967_295} step={1} size="sm" class="w-full min-w-0" {disabled} validateValue={(value) => validateTierPriority(tier.id, value)} label={strategyInputLabel} decreaseLabel={t('relay.aliases.routing.decrease')} increaseLabel={t('relay.aliases.routing.increase')} />
							{:else}
								<Counter id={`tier-setting-${tier.id}`} bind:value={tier.context_window} min={0} max={10_000_000} step={1000} size="sm" class="w-full min-w-0" {disabled} label={strategyInputLabel} decreaseLabel={t('relay.aliases.routing.decrease')} increaseLabel={t('relay.aliases.routing.increase')} />
							{/if}
						</Field.Field>
						<Field.Field class="gap-2">
							<Field.Label class="text-xs" title={t('relay.aliases.routing.selector_desc')}>{t('relay.aliases.routing.same_layer')}</Field.Label>
							<div class="grid grid-cols-2 gap-2" role="group" aria-label={t('relay.aliases.routing.same_layer')}>
								{#each selectorOptions() as option (option.value)}
									<EditorBeam enabled={!disabled} active={tier.selector === option.value} class="min-w-0">
										<Button type="button" variant={tier.selector === option.value ? 'outline' : 'ghost'} size="sm" class={cn(optionButtonClass(tier.selector === option.value), 'w-full')} aria-pressed={tier.selector === option.value} data-selected={tier.selector === option.value} title={option.hint} onclick={() => setTierSelector(tier, option.value)} {disabled}>
											<span class="truncate">{option.label}</span>
											{#if tier.selector === option.value}
												<Icon name="check" size={13} class="text-muted-foreground" />
											{/if}
										</Button>
									</EditorBeam>
								{/each}
							</div>
						</Field.Field>
							{#if priorityWarning(tier)}
								<p class="text-latency-orange flex items-center gap-2 text-xs" role="alert" transition:slide={{ duration: prefersReducedMotion.current ? 0 : 180, easing: cubicOut }}>
									<Icon name="alert-circle" size={14} class="shrink-0" />
									<span>{priorityWarning(tier)}</span>
								</p>
							{/if}
					</div>
				{/if}
				<!-- 当前层路由：空态、可拖拽模型卡与插入点。 -->
				{#if tier.routes.length === 0}
					{#if routeDrop?.tier === tier.id}<div class="border-primary mx-2 border-s-2 border-solid" aria-hidden="true"></div>{/if}
					<p class="text-muted-foreground px-4 py-9 text-center text-xs" ondragover={(event) => overList(event, tier)} ondrop={(event) => drop(event, tier.id)}>{t('relay.aliases.routing.empty_tier')}</p>
				{:else}
						<ul class="flex flex-wrap gap-1.5 p-2 select-none" aria-label={formatKey('relay.aliases.routing.tier_routes', { tier: tierIndex + 1 })} ondragover={(event) => overList(event, tier)} ondrop={(event) => drop(event, tier.id)}>
							{#each tier.routes as route, routeIndex (routeIdentity(route))}
								<li data-route={routeIdentity(route)} class={cn('relative z-[2] h-9 overflow-hidden rounded-lg border transition-colors', dragged?.route === routeIdentity(route) && 'opacity-70 ring-1 ring-primary/40')} ondragover={(event) => overRoute(event, tier, tier.routes, routeIndex)} ondrop={(event) => drop(event, tier.id)}>
								{#if routeDrop?.tier === tier.id && routeDrop.before === routeIdentity(route)}
									<div class="pointer-events-none absolute inset-y-0 start-0 z-10 border-primary border-s-2 border-solid" aria-hidden="true"></div>
								{/if}
									<!-- 常驻 sizer：内容宽度始终由 summary 撑出，两个视图绝对定位交叉淡切，不闪动 -->
									<div
										class="flex h-full w-full cursor-grab items-center gap-1.5 p-2 transition-colors group-hover/route:bg-muted/30 active:cursor-grabbing"
										data-route-summary
										role="button"
										tabindex="0"
										aria-expanded={openRoute === routeIdentity(route)}
										aria-disabled={disabled}
										data-disabled={disabled ? '' : undefined}
										draggable={!disabled}
										ondragstart={(event) => startRouteDrag(event, tier.id, route)}
										ondragend={finishRouteDrag}
										onclick={() => (openRoute = openRoute === routeIdentity(route) ? null : routeIdentity(route))}
										onkeydown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); openRoute = openRoute === routeIdentity(route) ? null : routeIdentity(route) } }}
									>
										<span class="grid min-w-0 flex-1 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-1">
											<span class="block min-w-0 truncate font-mono text-xs" title={route.upstream_model}>{route.upstream_model}</span>
											<span class="text-muted-foreground shrink-0 text-[10px] tabular-nums" title={formatKey('relay.aliases.routing.route_number', { value: routeIndex + 1 })}>#{routeIndex + 1}</span>
											<span class="text-muted-foreground block min-w-0 truncate text-[10px] leading-tight" title={channels.find((item) => item.key === route.channel_key)?.name}>{channels.find((item) => item.key === route.channel_key)?.name ?? t('relay.aliases.routing.channel_missing')}</span>
										</span>
									</div>
									{#if openRoute === routeIdentity(route)}
										<!-- svelte-ignore a11y_click_events_have_key_events a11y_no_static_element_interactions -->
										<div class="absolute inset-0 flex items-center justify-start gap-1 bg-background p-2" data-route-actions onclick={(event) => { if ((event.target as HTMLElement).closest('button')) return; openRoute = null }} transition:fade|local={{ duration: prefersReducedMotion.current ? 0 : 140 }}>
											<CopyButton
												iconSize={13}
												size="icon-sm"
												class="shrink-0 text-muted-foreground"
												label={t('relay.aliases.routing.copy_route')}
												oncopy={async () => {
													// insecure origin 下 clipboard API 可能被拒；退回 execCommand 兜底。
													try {
														await navigator.clipboard.writeText(route.upstream_model)
													} catch {
														const scratch = document.createElement('textarea')
														scratch.value = route.upstream_model
														scratch.style.position = 'fixed'
														scratch.style.opacity = '0'
														document.body.append(scratch)
														scratch.select()
														document.execCommand('copy')
														scratch.remove()
													}
												}}
											/>
											<DeleteButton
												iconSize={13}
												size="icon-sm"
												class="shrink-0"
												{disabled}
												action={() => { openRoute = null; tier.routes = tier.routes.filter((item) => routeIdentity(item) !== routeIdentity(route)) }}
											/>
											<IconButton size="sm" class="shrink-0" aria-label={t('common.close')} {disabled} onclick={() => (openRoute = null)}><Icon name="x" size={13} /></IconButton>
										</div>
									{/if}
							</li>
						{/each}
						{#if routeDrop?.tier === tier.id && routeDrop.before === null}
							<li class="border-primary list-none border-s-2 border-solid" aria-hidden="true"></li>
						{/if}
					</ul>
				{/if}
				</div>
				{/if}
			</div>
			</div>
		{/each}
		<!-- 新增分层入口：占位卡承载四个策略按钮。 -->
		<!-- 外层不能用 <button>（嵌套 button 非法）；role=button + Enter/Space 键盘路径补齐。 -->
		<div
			class="border-line-default text-muted-foreground hover:border-primary hover:text-primary flex min-h-40 cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border border-dashed p-3 transition-colors aria-disabled:pointer-events-none aria-disabled:opacity-50"
			role="button"
			tabindex="0"
			aria-label={t('relay.aliases.routing.add_tier')}
			title={t('relay.aliases.routing.add_tier')}
			aria-disabled={disabled}
			onclick={() => addTier(routing.tiers.length)}
			onkeydown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); addTier(routing.tiers.length) } }}
		>
			<Icon name="plus" size={32} />
			<span class="grid grid-cols-2 gap-1.5">
				{#each selectorOptions() as option (option.value)}
					<Button
						type="button"
						variant="ghost"
						size="sm"
						class={optionButtonClass(false)}
						aria-label={formatKey('relay.aliases.routing.add_tier_with', { strategy: option.label })}
						onclick={(event) => { event.stopPropagation(); addTierWith(option.value) }}
						{disabled}
					>
						<span class="truncate">{option.label}</span>
					</Button>
				{/each}
			</span>
		</div>
	</div>
	</div>
</FormPanel>

<style>
	/* 拖放插入点使用四边点阵，避免遮挡模型卡内容。 */
	.route-drop-dots {
		background-image:
			radial-gradient(circle, var(--primary) 1.3px, transparent 1.5px),
			radial-gradient(circle, var(--primary) 1.3px, transparent 1.5px),
			radial-gradient(circle, var(--primary) 1.3px, transparent 1.5px),
			radial-gradient(circle, var(--primary) 1.3px, transparent 1.5px);
		background-size:
			7px 3px,
			7px 3px,
			3px 7px,
			3px 7px;
		background-position:
			0 0,
			0 100%,
			0 0,
			100% 0;
		background-repeat: repeat-x, repeat-x, repeat-y, repeat-y;
	}
</style>
