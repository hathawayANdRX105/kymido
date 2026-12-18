import {
	channelModelAlias,
	channelModelUpstream,
	type AliasLayerStrategy,
	type AliasRoute,
	type AliasRouteTier,
	type AliasRouting,
	type ChannelDto,
} from '$api'

const MAX_TIER_PRIORITY = 4_294_967_295
const MAX_CONTEXT_WINDOW = 10_000_000
const CONTEXT_WINDOW_STEP = 1000

export function routeIdentity(route: Pick<AliasRoute, 'channel_key' | 'upstream_model'>): string {
	return JSON.stringify([route.channel_key, route.upstream_model])
}

// 拖放按列表顺序保存。先检查源路由和目标锚点，再移动对象以保留其字段。
export function moveRoutingRoute(
	routing: AliasRouting,
	sourceTierId: string,
	routeId: string,
	targetTierId: string,
	before: string | null,
): boolean {
	if (routeId === before) return false
	const source = routing.tiers.find((tier) => tier.id === sourceTierId)
	const target = routing.tiers.find((tier) => tier.id === targetTierId)
	const sourceIndex = source?.routes.findIndex((route) => routeIdentity(route) === routeId) ?? -1
	if (!source || !target || sourceIndex < 0) return false
	if (before !== null && !target.routes.some((route) => routeIdentity(route) === before)) return false

	const [route] = source.routes.splice(sourceIndex, 1)
	if (!route) return false
	const targetIndex = before === null
		? target.routes.length
		: target.routes.findIndex((item) => routeIdentity(item) === before)
	target.routes.splice(targetIndex, 0, route)
	return true
}

export function orderTiersByDisplay(routing: AliasRouting): AliasRouteTier[] {
	return [...routing.tiers].sort((a, b) =>
		routing.strategy === 'priority'
			? b.priority - a.priority
			: (a.context_window || Number.MAX_SAFE_INTEGER) -
				(b.context_window || Number.MAX_SAFE_INTEGER),
	)
}

function nextUnusedBound(
	values: number[],
	minimum: number,
	maximum: number,
	step: number,
): number | null {
	const used = new Set(values)
	let largest = minimum - 1
	for (const value of used) {
		if (Number.isSafeInteger(value) && value >= minimum && value <= maximum)
			largest = Math.max(largest, value)
	}

	const preferred = Math.min(maximum, largest + step)
	if (!used.has(preferred)) return preferred
	for (let candidate = minimum; candidate <= maximum; candidate += 1) {
		if (!used.has(candidate)) return candidate
	}
	return null
}

// 新优先级先取最高值之后；上下文先补兜底，再扩展有限窗口，满边界时复用空位。
// 只创建新层，已有层的边界、选择器和模型不参与重编号。
export function createRoutingTier(routing: AliasRouting, id: string): AliasRouteTier | null {
	const priority = nextUnusedBound(
		routing.tiers.map((tier) => tier.priority),
		0,
		MAX_TIER_PRIORITY,
		1,
	)
	const contextWindows = routing.tiers.map((tier) => tier.context_window)
	const contextWindow = contextWindows.includes(0)
		? nextUnusedBound(contextWindows, 1, MAX_CONTEXT_WINDOW, CONTEXT_WINDOW_STEP)
		: 0
	if ((routing.strategy === 'priority' ? priority : contextWindow) === null) return null

	return {
		id,
		priority: priority ?? 0,
		context_window: contextWindow ?? 0,
		selector: 'p2c',
		routes: [],
	}
}

// 按用户看到的层 ID 删除目标层，并把其中的模型交给相邻层。
export function removeTierById(routing: AliasRouting, tierId: string): boolean {
	if (routing.tiers.length <= 1) return false

	const displayOrder = orderTiersByDisplay(routing)
	const index = displayOrder.findIndex((tier) => tier.id === tierId)
	if (index < 0) return false

	const removedTier = routing.tiers.find((tier) => tier.id === tierId)
	const neighbor = displayOrder[index > 0 ? index - 1 : 1]
	const targetTier = neighbor && routing.tiers.find((tier) => tier.id === neighbor.id)
	if (!removedTier || !targetTier) return false

	targetTier.routes.push(...removedTier.routes)
	routing.tiers = routing.tiers.filter((tier) => tier.id !== tierId)
	return true
}

// 旧渠道映射在首次编辑时成为别名的初始路由，保留上游模型名和渠道权重。
export function initialRouting(alias: string, channels: ChannelDto[]): AliasRouting {
	const routes = channels.flatMap((channel) =>
		(channel.models ?? [])
			.filter((model) => channelModelAlias(model) === alias)
			.map((model) => ({
				channel_key: channel.key,
				upstream_model: channelModelUpstream(model) || alias,
				// 权重不再由界面设置；同层策略取代了手工配比。
				weight: 1,
			})),
	)
	return {
		strategy: 'priority',
		tiers: [
			{
				id: 'primary',
				priority: 1,
				context_window: 0,
				selector: 'p2c',
				routes: routes.filter(
					(route, index) =>
						routes.findIndex((other) => routeIdentity(other) === routeIdentity(route)) === index,
				),
			},
			// 后备层：上下文策略需要 0 容量兜底，优先级策略也需要最低一层。
			{ id: 'fallback', priority: 0, context_window: 0, selector: 'p2c', routes: [] },
		],
	}
}

export function availableModels(channel: ChannelDto): string[] {
	return [
		...new Set(
			(channel.models ?? [])
				.map((entry) => {
					const alias = channelModelAlias(entry)
					return alias ? channelModelUpstream(entry) || alias : ''
				})
				.filter(Boolean),
		),
	]
}

// 策略切换时重映射边界，保留上下文策略中的无限容量后备层。
export function changeLayerStrategy(routing: AliasRouting, strategy: AliasLayerStrategy): void {
	if (routing.strategy === strategy) return
	if (strategy === 'priority') {
		routing.tiers.sort((a, b) => {
			const aWindow = a.context_window === 0 ? Number.MAX_SAFE_INTEGER : a.context_window
			const bWindow = b.context_window === 0 ? Number.MAX_SAFE_INTEGER : b.context_window
			return aWindow - bWindow
		})
		routing.tiers.forEach((tier, index) => {
			tier.priority = routing.tiers.length - index - 1
		})
	} else {
		routing.tiers.sort((a, b) => b.priority - a.priority)
		const boundedTierCount = Math.max(0, routing.tiers.length - 1)
		const step = MAX_CONTEXT_WINDOW / (boundedTierCount + 1)
		routing.tiers.forEach((tier, index) => {
			tier.context_window = index < boundedTierCount ? Math.floor(step * (index + 1)) : 0
		})
	}
	routing.strategy = strategy
}

export function routingIsValid(routing: AliasRouting): boolean {
	if (routing.tiers.length === 0) return false
	const ids = new Set<string>()
	const bounds = new Set<number>()
	const routes = new Set<string>()
	let routeCount = 0
	for (const tier of routing.tiers) {
		const bound = routing.strategy === 'priority' ? tier.priority : tier.context_window
		if (ids.has(tier.id) || !Number.isSafeInteger(bound) || bound < 0 || bounds.has(bound))
			return false
		if (routing.strategy === 'priority' && bound > MAX_TIER_PRIORITY) return false
		if (routing.strategy === 'context' && bound > MAX_CONTEXT_WINDOW) return false
		ids.add(tier.id)
		bounds.add(bound)
		for (const route of tier.routes) {
			const id = routeIdentity(route)
			if (
				!route.channel_key ||
				!route.upstream_model ||
				routes.has(id) ||
				!Number.isSafeInteger(route.weight) ||
				route.weight < 0 ||
				route.weight > 4_294_967_295
			)
				return false
			routes.add(id)
			routeCount += 1
		}
	}
	return routeCount > 0
}
