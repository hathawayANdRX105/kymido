import { afterEach, describe, expect, it, vi } from 'vitest'
import { tick } from 'svelte'
import { TranscriptScroll } from './transcript_scroll.svelte.js'

function fakeViewport(): HTMLElement {
	return {
		scrollTop: 120,
		scrollHeight: 1_000,
		clientHeight: 300,
	} as HTMLElement
}

afterEach(() => {
	vi.unstubAllGlobals()
})

describe('会话完成时的滚动', () => {
	it('用户没有聚焦页面时不自动滚动，只折叠工作过程', async () => {
		vi.stubGlobal('document', { visibilityState: 'hidden', hasFocus: () => false })
		const viewport = fakeViewport()
		const scroll = new TranscriptScroll({
			viewport: () => viewport,
		})

		scroll.onLiveChange(true)
		scroll.onLiveChange(false)
		scroll.syncComposerHeight(80)
		await tick()

		expect(viewport.scrollTop).toBe(120)
		expect(scroll.collapseWork).toBe(true)
	})

	it('用户聚焦页面且仍在贴底时，完成后继续贴住最新内容', async () => {
		vi.stubGlobal('document', { visibilityState: 'visible', hasFocus: () => true })
		const viewport = fakeViewport()
		const scroll = new TranscriptScroll({
			viewport: () => viewport,
		})

		scroll.onLiveChange(true)
		scroll.onLiveChange(false)
		await tick()

		expect(viewport.scrollTop).toBe(700)
		expect(scroll.collapseWork).toBe(false)
	})

	it('回合结束时清理静置跟随计时器', () => {
		vi.useFakeTimers()
		try {
			const scroll = new TranscriptScroll({ viewport: () => fakeViewport() })
			scroll.onLiveChange(true)
			expect(vi.getTimerCount()).toBeGreaterThan(0)
			scroll.onLiveChange(false)
			expect(vi.getTimerCount()).toBe(0)
		} finally {
			vi.useRealTimers()
		}
	})
})

function scrollViewport(top = 0): HTMLElement {
	return {
		scrollTop: top,
		scrollHeight: 1_000,
		clientHeight: 300,
		addEventListener: () => {},
		removeEventListener: () => {},
		getBoundingClientRect: () => ({ top: 0 }),
	} as unknown as HTMLElement
}

function fakeContent(viewport: HTMLElement): HTMLElement {
	const user = {
		getAttribute: () => 'user',
		getBoundingClientRect: () => ({ top: 400 - viewport.scrollTop }),
	}
	const assistant = { getAttribute: () => 'assistant', getBoundingClientRect: () => ({ top: 0 }) }
	return { querySelectorAll: () => [user, assistant] } as unknown as HTMLElement
}

function stubBrowser(): void {
	vi.stubGlobal('document', {
		visibilityState: 'visible',
		hasFocus: () => true,
		addEventListener: () => {},
		removeEventListener: () => {},
	})
	vi.stubGlobal('window', { addEventListener: () => {}, removeEventListener: () => {} })
	vi.stubGlobal(
		'ResizeObserver',
		class {
			observe() {}
			disconnect() {}
		},
	)
	vi.stubGlobal(
		'MutationObserver',
		class {
			observe() {}
			disconnect() {}
		},
	)
}

describe('按会话保存滚动状态', () => {
	it('首次进入已完成会话时把用户消息放到顶部', async () => {
		stubBrowser()
		const viewport = scrollViewport()
		const scroll = new TranscriptScroll({ viewport: () => viewport })
		scroll.attach(fakeContent(viewport), viewport)

		scroll.syncFollow('session-1', false)
		await tick()

		expect(viewport.scrollTop).toBe(392)
	})

	it('切回空闲会话恢复它自己的滚动位置', async () => {
		stubBrowser()
		const viewport = scrollViewport()
		const scroll = new TranscriptScroll({ viewport: () => viewport })
		scroll.attach(fakeContent(viewport), viewport)
		scroll.syncFollow('a', false)
		await tick()

		viewport.scrollTop = 120
		scroll.syncFollow('b', false)
		await tick()
		scroll.syncFollow('a', false)
		await tick()

		expect(viewport.scrollTop).toBe(120)
	})

	it('离开时仍在运行的会话，完成后再进入回到用户消息顶部', async () => {
		stubBrowser()
		const viewport = scrollViewport()
		const scroll = new TranscriptScroll({ viewport: () => viewport })
		scroll.attach(fakeContent(viewport), viewport)

		scroll.syncFollow('running', true)
		await tick()
		expect(viewport.scrollTop).toBe(700)

		scroll.syncFollow('other', false)
		await tick()
		scroll.syncFollow('running', false)
		await tick()

		expect(viewport.scrollTop).toBe(392)
	})
})
