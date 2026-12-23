import { describe, expect, it } from 'vitest'
import { resolveHash } from '$router/nav.js'
import { navDomains, navDomainsForRole } from './nav.js'

describe('移动端导航装配', () => {
	it('harness 关闭时不加入 harness 域', () => {
		const ids = navDomains(false).map((domain) => domain.id)
		expect(ids).toEqual(['insights', 'admin', 'presets'])
	})

	it('harness 打开时 harness 域在最前，即默认落地页', () => {
		const ids = navDomains(true).map((domain) => domain.id)
		expect(ids).toEqual(['harness', 'insights', 'admin', 'presets'])
	})

	it('默认 hash 落到 harness chat', () => {
		const domains = navDomains(true)
		expect(resolveHash(domains, '')).toEqual({ domain: 0, section: 0, item: 0 })
		const first = domains[0].sections[0].items[0]
		expect(first.id).toBe('harness-chat')
	})

	it('harness 关闭时首页回落到总览', () => {
		const domains = navDomains(false)
		expect(resolveHash(domains, '')).toEqual({ domain: 0, section: 0, item: 0 })
		expect(domains[0].sections[0].items[0].id).toBe('overview')
	})

	it('管理员保留管理页面', () => {
		const domains = navDomainsForRole(100, true)
		const itemIds = domains.flatMap((domain) =>
			domain.sections.flatMap((section) => section.items.map((item) => item.id)),
		)
		expect(itemIds).toContain('overview')
		expect(itemIds).toContain('harness-chat')
		expect(itemIds).toContain('channels')
	})

	it('非管理员被过滤掉仅管理员的页面', () => {
		expect(navDomainsForRole(1, true)).toEqual([])
	})

	it('域根 hash 落到该域的第一个页面', () => {
		const domains = navDomains()
		expect(resolveHash(domains, '#harness')).toEqual({ domain: 0, section: 0, item: 0 })
		expect(resolveHash(domains, '#insights')).toEqual({ domain: 1, section: 0, item: 0 })
		expect(resolveHash(domains, '#admin')).toEqual({ domain: 2, section: 0, item: 0 })
		expect(resolveHash(domains, '#nope')).toBeNull()
	})
})
