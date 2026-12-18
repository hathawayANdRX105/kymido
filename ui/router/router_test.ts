import { describe, expect, it, vi } from 'vitest'
import { router } from './router.svelte.js'
import type { NavDomain } from './nav.js'
import { MemoryWindow } from '../../tests/browser-storage.js'

describe('hash 路由生命周期', () => {
	// Purpose：浏览器导航必须报告认证状态与已注册的目标，且独立于页面状态。
	// Scenario：hashchange 从登录页经过两个懒加载路由，随后监听器被销毁。
	// Acceptance：路由标记在生命周期内更新，之后没有游离的监听器再改动它们。
	it('仅在路由启动期间监听 hash 变化', () => {
		const previous = {
			requestedHash: router.requestedHash,
			activeHash: router.activeHash,
			isAuth: router.isAuth,
			errorStatus: router.errorStatus,
			domains: router.domains,
		}
		const domains: NavDomain[] = [
			{
				id: 'test-domain',
				labelKey: 'test.domain',
				icon: 'key',
				sections: [
					{
						id: 'test-section',
						labelKey: 'test.section',
						items: ['keys', 'usage'].map((id) => ({
							id,
							labelKey: `test.${id}`,
							icon: 'key',
							page: async () => {
								throw new Error('Routing does not load page implementations')
							},
						})),
					},
				],
			},
		]
		const browser = Object.assign(new MemoryWindow(), { location: { hash: '#login' } })
		vi.stubGlobal('window', browser)
		const stop = router.start(domains)
		try {
			expect(router.isAuth).toBe(true)
			for (const hash of ['#keys', '#usage']) {
				browser.location.hash = hash
				browser.dispatchEvent(new Event('hashchange'))
				expect(router.requestedHash).toBe(hash)
				expect(router.isAuth).toBe(false)
				expect(router.activeRoute).not.toBeNull()
			}
			stop()
			browser.location.hash = '#login'
			browser.dispatchEvent(new Event('hashchange'))
			expect(router.requestedHash).toBe('#usage')
		} finally {
			stop()
			Object.assign(router, previous)
			vi.unstubAllGlobals()
		}
	})

	it('在解析 hash 前允许会话守卫重定向受保护路由', () => {
		const previous = {
			requestedHash: router.requestedHash,
			activeHash: router.activeHash,
			isAuth: router.isAuth,
			errorStatus: router.errorStatus,
			domains: router.domains,
		}
		const domains: NavDomain[] = [
			{
				id: 'test-domain',
				labelKey: 'test.domain',
				icon: 'key',
				sections: [
					{
						id: 'test-section',
						labelKey: 'test.section',
						items: [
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
		]
		const browser = Object.assign(new MemoryWindow(), { location: { hash: '#login' } })
		const guard = vi.fn((hash: string) => {
			if (hash === '#keys') browser.location.hash = '#login'
		})
		vi.stubGlobal('window', browser)
		const stop = router.start(domains, guard)
		try {
			browser.location.hash = '#keys'
			browser.dispatchEvent(new Event('hashchange'))
			expect(guard).toHaveBeenLastCalledWith('#keys')
			expect(router.requestedHash).toBe('#login')
			expect(router.isAuth).toBe(true)
		} finally {
			stop()
			Object.assign(router, previous)
			vi.unstubAllGlobals()
		}
	})
})
