import { describe, expect, it, vi } from 'vitest'
import { router } from './router.svelte.js'
import type { NavDomain } from './nav.js'
import { MemoryWindow } from '../../tests/browser-storage.js'

function testDomains(): NavDomain[] {
	return [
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
}

function resetRouter(): void {
	Object.assign(router, {
		requestedHash: '',
		activeHash: '',
		errorStatus: null,
		domains: [],
	})
}

function memoryBrowser(hash: string): MemoryWindow & { location: { hash: string } } {
	return Object.assign(new MemoryWindow(), { location: { hash } })
}

describe('hash 路由生命周期', () => {
	it('start 安装 hashchange 监听，stop 后不再响应', () => {
		const browser = memoryBrowser('#keys')
		vi.stubGlobal('window', browser)
		const stop = router.start(testDomains())
		try {
			expect(router.requestedHash).toBe('#keys')
			expect(router.activeHash).toBe('#keys')
			expect(router.errorStatus).toBeNull()

			browser.location.hash = '#usage'
			browser.dispatchEvent(new Event('hashchange'))
			expect(router.requestedHash).toBe('#usage')
			expect(router.activeRoute).toEqual({ domain: 0, section: 0, item: 1 })

			stop()
			browser.location.hash = '#keys'
			browser.dispatchEvent(new Event('hashchange'))
			expect(router.requestedHash).toBe('#usage')
		} finally {
			stop()
			resetRouter()
			vi.unstubAllGlobals()
		}
	})

	it('未知 hash 置 not_found，空 hash 归一化到首页', () => {
		const browser = memoryBrowser('#nope')
		vi.stubGlobal('window', browser)
		const stop = router.start(testDomains())
		try {
			expect(router.requestedHash).toBe('#nope')
			expect(router.errorStatus).toBe('not_found')
			expect(router.notFound).toBe(true)

			browser.location.hash = ''
			browser.dispatchEvent(new Event('hashchange'))
			expect(router.requestedHash).toBe('')
			expect(router.errorStatus).toBeNull()
			expect(router.activeHash).toBe('#keys')
			expect(router.homeHash).toBe('#keys')
		} finally {
			stop()
			resetRouter()
			vi.unstubAllGlobals()
		}
	})

	it('beforeSync 可以在解析前重定向目标', () => {
		const browser = memoryBrowser('#keys')
		vi.stubGlobal('window', browser)
		const guard = vi.fn((hash: string) => {
			if (hash === '#keys') browser.location.hash = '#usage'
		})
		const stop = router.start(testDomains(), guard)
		try {
			browser.location.hash = '#keys'
			browser.dispatchEvent(new Event('hashchange'))
			expect(guard).toHaveBeenLastCalledWith('#keys')
			expect(router.requestedHash).toBe('#usage')
			expect(router.activeHash).toBe('#usage')
			expect(router.errorStatus).toBeNull()
		} finally {
			stop()
			resetRouter()
			vi.unstubAllGlobals()
		}
	})
})
