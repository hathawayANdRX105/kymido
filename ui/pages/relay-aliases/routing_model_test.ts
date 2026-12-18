import { describe, expect, it } from 'vitest'
import type { AliasRouting, ChannelDto, ChannelModel } from '$api'
import {
	changeLayerStrategy,
	createRoutingTier,
	initialRouting,
	moveRoutingRoute,
	availableModels,
	orderTiersByDisplay,
	removeTierById,
	routeIdentity,
	routingIsValid,
} from './routing_model.js'

const primary: ChannelDto = {
	key: 'channel-primary',
	name: 'Primary',
	channel_type: 'openai',
	base_url: 'https://primary.example.test',
	key_count: 2,
	keys: null,
	models: [
		{ alias: 'gpt-public', upstream: 'gpt-upstream' },
		{ alias: 'other-public', upstream: 'other-upstream' },
	],
	groups: [],
	weight: 7,
	status: 1,
	tags: null,
	settings: {},
	test_model: null,
	remark: '',
	created_at: '',
	updated_at: '',
}

const route = { channel_key: 'channel-primary', upstream_model: 'gpt-upstream', weight: 1 }

describe('别名路由配置模型', () => {
	it('从旧渠道别名映射初始化对应路由，不搬入其他公开模型', () => {
		expect(initialRouting('gpt-public', [primary])).toEqual({
			strategy: 'priority',
			tiers: [
				{ id: 'primary', priority: 1, context_window: 0, selector: 'p2c', routes: [route] },
				{ id: 'fallback', priority: 0, context_window: 0, selector: 'p2c', routes: [] },
			],
		})
	})

	it('模型候选使用渠道实际转发的上游模型', () => {
		expect(availableModels(primary)).toEqual(['gpt-upstream', 'other-upstream'])
		expect(routeIdentity(route)).toBe('["channel-primary","gpt-upstream"]')
	})

	it('渠道上游不是字符串时回退别名并忽略无法投影的对象', () => {
		const channel: ChannelDto = {
			...primary,
			models: [
				{ alias: 'fallback-model', upstream: 42 },
				{ alias: 'mapped-model', upstream: 'provider-model' },
				{ upstream: 'missing-alias' },
				{ alias: 42, upstream: 'invalid-alias' },
			] as ChannelModel[],
		}

		expect(availableModels(channel)).toEqual(['fallback-model', 'provider-model'])
		expect(initialRouting('fallback-model', [channel]).tiers[0]?.routes[0]?.upstream_model).toBe(
			'fallback-model',
		)
	})

	it('拖动把手可按列表插入位置调整模型并跨层转移', () => {
		const first = { channel_key: 'channel-a', upstream_model: 'first', weight: 20 }
		const second = { channel_key: 'channel-a', upstream_model: 'second', weight: 30 }
		const third = { channel_key: 'channel-a', upstream_model: 'third', weight: 10 }
		const routing: AliasRouting = {
			strategy: 'priority',
			tiers: [
				{
					id: 'primary',
					priority: 1,
					context_window: 0,
					selector: 'p2c',
					routes: [first, second, third],
				},
				{ id: 'backup', priority: 0, context_window: 0, selector: 'p2c', routes: [] },
			],
		}

		expect(
			moveRoutingRoute(routing, 'primary', routeIdentity(third), 'primary', routeIdentity(first)),
		).toBe(true)
		expect(routing.tiers[0]?.routes.map((route) => route.upstream_model)).toEqual([
			'third',
			'first',
			'second',
		])
		expect(moveRoutingRoute(routing, 'primary', routeIdentity(first), 'backup', null)).toBe(true)
		expect(routing.tiers[0]?.routes.map((route) => route.upstream_model)).toEqual([
			'third',
			'second',
		])
		expect(routing.tiers[1]?.routes.map((route) => route.upstream_model)).toEqual(['first'])
	})

	it('无效的拖放目标不会移除原路由', () => {
		const route = { channel_key: 'channel-a', upstream_model: 'first', weight: 1 }
		const routing: AliasRouting = {
			strategy: 'priority',
			tiers: [
				{ id: 'primary', priority: 1, context_window: 0, selector: 'p2c', routes: [route] },
				{ id: 'backup', priority: 0, context_window: 0, selector: 'p2c', routes: [] },
			],
		}

		expect(
			moveRoutingRoute(routing, 'primary', routeIdentity(route), 'backup', '["missing","route"]'),
		).toBe(false)
		expect(routing.tiers[0]?.routes).toEqual([route])
		expect(routing.tiers[1]?.routes).toEqual([])
	})

	it('按界面顺序显示分层而不修改保存顺序', () => {
		const routing: AliasRouting = {
			strategy: 'priority',
			tiers: [
				{ id: 'low', priority: 1, context_window: 0, selector: 'p2c', routes: [] },
				{ id: 'high', priority: 3, context_window: 0, selector: 'p2c', routes: [] },
				{ id: 'middle', priority: 2, context_window: 0, selector: 'p2c', routes: [] },
			],
		}

		expect(orderTiersByDisplay(routing).map((tier) => tier.id)).toEqual(['high', 'middle', 'low'])
		expect(routing.tiers.map((tier) => tier.id)).toEqual(['low', 'high', 'middle'])
	})

	it('新增优先级层保留已有自定义边界、模型和选择器，新层显示在最高优先级', () => {
		const routing: AliasRouting = {
			strategy: 'priority',
			tiers: [
				{
					id: 'low',
					priority: 7,
					context_window: 128_000,
					selector: 'weighted_random',
					routes: [route],
				},
				{ id: 'high', priority: 42, context_window: 32_000, selector: 'p2c', routes: [] },
			],
		}
		const original = structuredClone(routing)
		const tier = createRoutingTier(routing, 'new')
		expect(routing).toEqual(original)
		expect(tier).toEqual({
			id: 'new',
			priority: 43,
			context_window: 0,
			selector: 'p2c',
			routes: [],
		})
		routing.tiers.push(tier!)
		expect(routing.tiers.slice(0, -1)).toEqual(original.tiers)
		expect(orderTiersByDisplay(routing).map((item) => item.id)).toEqual(['new', 'high', 'low'])
		expect(routingIsValid(routing)).toBe(true)
	})

	it('最高优先级达到 uint32 上限后新增层使用空位且不改动已有层', () => {
		const routing: AliasRouting = {
			strategy: 'priority',
			tiers: [
				{ id: 'max', priority: 4_294_967_295, context_window: 0, selector: 'p2c', routes: [route] },
				{
					id: 'zero',
					priority: 0,
					context_window: 32_000,
					selector: 'weighted_random',
					routes: [],
				},
				{ id: 'one', priority: 1, context_window: 64_000, selector: 'p2c', routes: [] },
			],
		}
		const original = structuredClone(routing)
		const tier = createRoutingTier(routing, 'new')
		expect(tier?.priority).toBe(2)
		routing.tiers.push(tier!)
		expect(routing.tiers.slice(0, -1)).toEqual(original.tiers)
		expect(new Set(routing.tiers.map((item) => item.priority)).size).toBe(4)
		expect(routingIsValid(routing)).toBe(true)
	})

	it('新增上下文层保留自定义窗口和无限容量后备层，按窗口显示在后备层之前', () => {
		const routing: AliasRouting = {
			strategy: 'context',
			tiers: [
				{
					id: 'fallback',
					priority: 7,
					context_window: 0,
					selector: 'weighted_random',
					routes: [route],
				},
				{ id: 'large', priority: 42, context_window: 128_000, selector: 'p2c', routes: [] },
				{ id: 'small', priority: 19, context_window: 32_000, selector: 'p2c', routes: [] },
			],
		}
		const original = structuredClone(routing)
		const tier = createRoutingTier(routing, 'new')
		expect(routing).toEqual(original)
		expect(tier?.context_window).toBe(129_000)
		routing.tiers.push(tier!)
		expect(routing.tiers.slice(0, -1)).toEqual(original.tiers)
		expect(orderTiersByDisplay(routing).map((item) => item.id)).toEqual([
			'small',
			'large',
			'new',
			'fallback',
		])
		expect(routingIsValid(routing)).toBe(true)
	})

	it.each([9_999_999, 10_000_000])(
		'已有 %i 上下文窗口时新增层仍在上限内使用唯一窗口',
		(largestWindow) => {
			const routing: AliasRouting = {
				strategy: 'context',
				tiers: [
					{ id: 'fallback', priority: 0, context_window: 0, selector: 'p2c', routes: [route] },
					{ id: 'one', priority: 5, context_window: 1, selector: 'weighted_random', routes: [] },
					{ id: 'max', priority: 10, context_window: largestWindow, selector: 'p2c', routes: [] },
				],
			}
			const original = structuredClone(routing)
			const tier = createRoutingTier(routing, 'new')
			expect(tier?.context_window).toBe(largestWindow === 10_000_000 ? 2 : 10_000_000)
			routing.tiers.push(tier!)
			expect(routing.tiers.slice(0, -1)).toEqual(original.tiers)
			expect(new Set(routing.tiers.map((item) => item.context_window)).size).toBe(4)
			expect(routingIsValid(routing)).toBe(true)
		},
	)

	it('上下文配置没有无限容量层时新增兜底，不修改已有有限窗口', () => {
		const routing: AliasRouting = {
			strategy: 'context',
			tiers: [
				{ id: 'only', priority: 10, context_window: 32_000, selector: 'p2c', routes: [route] },
			],
		}
		const original = structuredClone(routing)
		const tier = createRoutingTier(routing, 'fallback')
		expect(tier?.context_window).toBe(0)
		expect(routing).toEqual(original)
		routing.tiers.push(tier!)
		expect(routingIsValid(routing)).toBe(true)
	})

	it.each([
		['priority', 'upper', 'middle'],
		['priority', 'middle', 'upper'],
		['priority', 'lower', 'middle'],
		['context', 'upper', 'middle'],
		['context', 'middle', 'upper'],
		['context', 'lower', 'middle'],
	] as const)(
		'在 %s 策略删除 %s 层时按 ID 命中，模型交给 %s 层',
		(strategy, targetId, neighborId) => {
			const routing: AliasRouting = {
				strategy,
				tiers: [
					{
						id: 'lower',
						priority: 1,
						context_window: 0,
						selector: 'p2c',
						routes: [{ channel_key: 'lower-channel', upstream_model: 'lower-model', weight: 1 }],
					},
					{
						id: 'middle',
						priority: 2,
						context_window: 16_000,
						selector: 'p2c',
						routes: [{ channel_key: 'middle-channel', upstream_model: 'middle-model', weight: 2 }],
					},
					{
						id: 'upper',
						priority: 3,
						context_window: 8_000,
						selector: 'p2c',
						routes: [{ channel_key: 'upper-channel', upstream_model: 'upper-model', weight: 3 }],
					},
				],
			}

			expect(removeTierById(routing, targetId)).toBe(true)
			expect(routing.tiers.map((tier) => tier.id)).toEqual(
				['lower', 'middle', 'upper'].filter((id) => id !== targetId),
			)
			expect(
				routing.tiers
					.find((tier) => tier.id === neighborId)
					?.routes.map((route) => route.upstream_model),
			).toEqual([`${neighborId}-model`, `${targetId}-model`])
			expect(routing.tiers.flatMap((tier) => tier.routes)).toHaveLength(3)
		},
	)

	it('忽略不存在的层且不允许删除最后一层', () => {
		const routing = initialRouting('gpt-public', [primary])
		const original = structuredClone(routing)
		expect(removeTierById(routing, 'missing')).toBe(false)
		expect(routing).toEqual(original)
		expect(removeTierById(routing, 'fallback')).toBe(true)
		expect(removeTierById(routing, 'primary')).toBe(false)
		expect(routing.tiers.map((tier) => tier.id)).toEqual(['primary'])
	})

	// Purpose：切换层策略时保留无限上下文后备层并避免边界重复。
	// Scenario：三层优先级配置切换为上下文层，再切回优先级。
	// Acceptance：有限层有序且唯一；后备层保持 0；两次保存校验都通过。
	it('strategy changes preserve the unbounded fallback tier', () => {
		const routing: AliasRouting = {
			strategy: 'priority',
			tiers: [
				{ id: 'top', priority: 9, context_window: 0, selector: 'p2c', routes: [route] },
				{
					id: 'middle',
					priority: 4,
					context_window: 0,
					selector: 'p2c',
					routes: [{ channel_key: 'c2', upstream_model: 'm2', weight: 1 }],
				},
				{
					id: 'fallback',
					priority: 1,
					context_window: 0,
					selector: 'p2c',
					routes: [{ channel_key: 'c3', upstream_model: 'm3', weight: 1 }],
				},
			],
		}

		changeLayerStrategy(routing, 'context')
		expect(routing.tiers.map((tier) => tier.context_window)).toEqual([3_333_333, 6_666_666, 0])
		expect(routingIsValid(routing)).toBe(true)

		changeLayerStrategy(routing, 'priority')
		expect(routing.tiers.map((tier) => tier.priority)).toEqual([2, 1, 0])
		expect(routingIsValid(routing)).toBe(true)
	})

	it('接受同一策略下不同层边界与唯一渠道模型路由', () => {
		expect(
			routingIsValid({
				strategy: 'priority',
				tiers: [
					{
						id: 'high',
						priority: 10,
						context_window: 0,
						selector: 'weighted_random',
						routes: [route],
					},
					{
						id: 'low',
						priority: 0,
						context_window: 0,
						selector: 'p2c',
						routes: [{ channel_key: 'channel-backup', upstream_model: 'gpt-backup', weight: 1 }],
					},
				],
			}),
		).toBe(true)
	})

	it('拒绝空路由、重复边界、重复模型映射和无效权重', () => {
		const invalid: AliasRouting[] = [
			{
				strategy: 'priority',
				tiers: [{ id: 'one', priority: 0, context_window: 0, selector: 'p2c', routes: [] }],
			},
			{
				strategy: 'priority',
				tiers: [
					{ id: 'one', priority: 1, context_window: 0, selector: 'p2c', routes: [route] },
					{
						id: 'two',
						priority: 1,
						context_window: 0,
						selector: 'p2c',
						routes: [{ channel_key: 'channel-backup', upstream_model: 'gpt-backup', weight: 1 }],
					},
				],
			},
			{
				strategy: 'context',
				tiers: [
					{ id: 'one', priority: 0, context_window: 16_000, selector: 'p2c', routes: [route] },
					{ id: 'two', priority: 0, context_window: 32_000, selector: 'p2c', routes: [route] },
				],
			},
			{
				strategy: 'context',
				tiers: [
					{ id: 'one', priority: 0, context_window: 10_000_001, selector: 'p2c', routes: [route] },
				],
			},
		]

		for (const routing of invalid) expect(routingIsValid(routing)).toBe(false)
	})
})
