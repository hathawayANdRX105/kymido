import { describe, expect, it } from 'vitest'
import { resolveHash } from '$router/nav.js'
import { navDomains, navDomainsForRole } from './nav.js'

describe('开发入口导航装配', () => {
	it('包含全部页面域', () => {
		const ids = navDomains(false).map((domain) => domain.id)
		expect(ids).toEqual(['insights', 'forum', 'tavern', 'admin', 'presets', 'settings'])
	})

	it('非管理员不含管理页面', () => {
		const domains = navDomainsForRole(1, true)
		expect(domains.map((domain) => domain.id)).toEqual(['insights', 'forum', 'tavern', 'settings'])
		const itemIds = domains.flatMap((domain) =>
			domain.sections.flatMap((section) => section.items.map((item) => item.id)),
		)
		expect(itemIds).not.toContain('channels')
		expect(itemIds).not.toContain('overview')
		expect(itemIds).not.toContain('models')
		expect(itemIds).not.toContain('leaderboard')
		expect(itemIds).toContain('forum')
		expect(itemIds).not.toContain('harness-chat')
	})

	it('管理员保留管理页面', () => {
		const domains = navDomainsForRole(10, true)
		expect(domains.map((domain) => domain.id)).toContain('admin')
		const itemIds = domains.flatMap((domain) =>
			domain.sections.flatMap((section) => section.items.map((item) => item.id)),
		)
		expect(itemIds).toContain('harness-chat')
	})

	it('酒馆可路由并进入移动导航，设置仍留在侧栏', () => {
		const domains = navDomains()
		const dockIds = domains
			.filter((domain) => domain.showInDock !== false)
			.map((domain) => domain.id)
		expect(dockIds).toEqual(['insights', 'forum', 'tavern', 'harness', 'admin', 'presets'])
		expect(dockIds.map((id) => domains.find((domain) => domain.id === id)?.icon)).toEqual([
			'cat-relay',
			'cat-forum',
			'cat-tavern',
			'cat-harness',
			'cat-admin',
			'cat-settings',
		])
		expect(resolveHash(domains, '#tavern')).toEqual({ domain: 2, section: 0, item: 0 })
		expect(domains.find((domain) => domain.id === 'tavern')).toMatchObject({
			icon: 'cat-tavern',
			sections: [{ items: [{ icon: 'sparkles' }] }],
		})
		expect(domains.find((domain) => domain.id === 'settings')).toMatchObject({
			icon: 'cat-settings',
			showInDock: false,
			sections: [{ items: [{ icon: 'settings' }] }],
		})
	})
})
