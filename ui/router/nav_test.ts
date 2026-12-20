import { describe, expect, it } from 'vitest'
import {
	domainDefaultHash,
	filterNavDomainsForRole,
	normalizeHash,
	resolveHash,
	type NavDomain,
} from './nav.js'

/** 两个域：第一个有多个条目，第二个只有一个条目。 */
function domains(): NavDomain[] {
	return [
		{
			id: 'insights',
			labelKey: 'test.insights',
			icon: 'layout-grid',
			sections: [
				{
					id: 'overview',
					labelKey: 'test.overview',
					items: ['overview', 'models'].map((id) => ({
						id,
						labelKey: `test.${id}`,
						icon: 'key',
						page: async () => ({ default: class {} as never }),
					})),
				},
			],
		},
		{
			id: 'docs',
			labelKey: 'test.docs',
			icon: 'messages-square',
			sections: [
				{
					id: 'docs',
					labelKey: 'test.channels',
					items: [
						{
							id: 'docs:a',
							labelKey: 'test.docs_item',
							label: 'A',
							icon: 'hash',
							page: async () => ({ default: class {} as never }),
						},
						{
							id: 'docs:b',
							labelKey: 'test.docs_item',
							label: 'B',
							icon: 'hash',
							page: async () => ({ default: class {} as never }),
						},
					],
				},
			],
		},
	]
}

describe('hash 解析', () => {
	// 目的：条目标签优先取字面量，数据库支持的条目名不经 i18n 解析。
	// 场景：解析一个带 label 的条目。
	// 验收：返回该条目的 domain/section/item 索引。
	it('按条目 id 解析出三索引', () => {
		const route = resolveHash(domains(), '#docs:b')
		expect(route).toEqual({ domain: 1, section: 0, item: 1 })
	})

	// 目的：`#docs` 这类域根入口要落到域的默认条目，入口不必写重定向。
	// 场景：只给域 id，不给条目 id。
	// 验收：解析到该域的第一个条目。
	it('裸域 id 落到该域的默认条目', () => {
		expect(resolveHash(domains(), '#docs')).toEqual({ domain: 1, section: 0, item: 0 })
		expect(resolveHash(domains(), '#insights')).toEqual({ domain: 0, section: 0, item: 0 })
	})

	// 目的：域根本身不是合法条目，归一后必须是具体条目 hash。
	// 场景：对域根做归一。
	// 验收：得到第一个条目的规范 hash。
	it('域根归一成默认条目的规范 hash', () => {
		expect(normalizeHash(domains(), '#docs')).toBe('#docs:a')
		expect(domainDefaultHash(domains(), 1)).toBe('docs:a')
	})

	// 目的：未知 hash 仍要报 404，不能被域根回退吞掉。
	// 场景：解析不存在的 id。
	// 验收：返回 null。
	it('未知 hash 返回 null', () => {
		expect(resolveHash(domains(), '#nope')).toBeNull()
		expect(normalizeHash(domains(), '#nope')).toBeNull()
	})
})

describe('按角色过滤导航', () => {
	const mixed: NavDomain[] = [
		{
			id: 'insights',
			labelKey: 'test.insights',
			icon: 'layout-grid',
			sections: [
				{
					id: 'overview',
					labelKey: 'test.overview',
					items: [
						{
							id: 'overview',
							labelKey: 'test.overview',
							icon: 'key',
							page: async () => ({ default: class {} as never }),
							requiresAdmin: true,
						},
						{
							id: 'keys',
							labelKey: 'test.keys',
							icon: 'key',
							page: async () => ({ default: class {} as never }),
						},
					],
				},
			],
		},
		{
			id: 'docs',
			labelKey: 'test.docs',
			icon: 'hash',
			sections: [
				{
					id: 'docs',
					labelKey: 'test.docs',
					items: [
						{
							id: 'docs:general',
							labelKey: 'test.docs',
							icon: 'hash',
							page: async () => ({ default: class {} as never }),
						},
					],
				},
			],
		},
	]

	it('非管理员移除 requiresAdmin 条目并保留动态条目', () => {
		const domains = filterNavDomainsForRole(mixed, 1)
		expect(domains.map((domain) => domain.id)).toEqual(['insights', 'docs'])
		expect(domains[0].sections[0].items.map((item) => item.id)).toEqual(['keys'])
		expect(domains[1].sections[0].items.map((item) => item.id)).toEqual(['docs:general'])
	})

	it('管理员保留全部条目', () => {
		const domains = filterNavDomainsForRole(mixed, 10)
		expect(domains[0].sections[0].items.map((item) => item.id)).toEqual(['overview', 'keys'])
	})
})
