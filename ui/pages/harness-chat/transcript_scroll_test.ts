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

	it('回合开始与结束都不再安排静置跟随计时器', () => {
		vi.useFakeTimers()
		try {
			const scroll = new TranscriptScroll({ viewport: () => fakeViewport() })
			scroll.onLiveChange(true)
			expect(vi.getTimerCount()).toBe(0)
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

interface ScrollTestHarness {
	viewport: HTMLElement
	touch: () => void
	emitScroll: () => void
	grow: (height: number) => void
}

/** 只驱动真实 attach 注册的监听器，模拟浏览器“触摸先于 scroll”的事件顺序。 */
function scrollHarness(): ScrollTestHarness {
	stubBrowser()
	const listeners = new Map<string, () => void>()
	let resize: (() => void) | null = null
	vi.stubGlobal(
		'ResizeObserver',
		class {
			constructor(callback: () => void) {
				resize = callback
			}
			observe() {}
			disconnect() {}
		},
	)
	const viewport = scrollViewport(700)
	viewport.addEventListener = (name: string, listener: EventListener) => {
		listeners.set(name, listener as () => void)
	}
	const scroll = new TranscriptScroll({ viewport: () => viewport })
	scroll.attach(fakeContent(viewport), viewport)
	return {
		viewport,
		touch: () => listeners.get('touchmove')?.(),
		emitScroll: () => listeners.get('scroll')?.(),
		grow: (height) => {
			Object.defineProperty(viewport, 'scrollHeight', { value: height, configurable: true, writable: true })
			resize?.()
		},
	}
}

describe('底部手势接管', () => {
	it('从底部开始上滑时不被旧位置重新吸住', () => {
		const { viewport, touch, emitScroll } = scrollHarness()
		touch()
		viewport.scrollTop = 690
		emitScroll()
		touch()
		viewport.scrollTop = 650
		emitScroll()
		expect(viewport.scrollTop).toBe(650)
	})

	it('离开底部区域后重新回到底部才恢复跟随', async () => {
		const { viewport, touch, emitScroll, grow } = scrollHarness()
		touch()
		viewport.scrollTop = 600
		emitScroll()
		viewport.scrollTop = 695
		emitScroll()
		grow(1_050)
		await tick()
		expect(viewport.scrollTop).toBe(750)
	})
})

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

describe('内容折叠展开时的滚动', () => {
	function clickableViewport(): {
		viewport: HTMLElement & { scrollHeight: number }
		fire: (type: string, event: unknown) => void
	} {
		const handlers = new Map<string, Array<(event: unknown) => void>>()
		const viewport = {
			scrollTop: 120,
			scrollHeight: 1_000,
			clientHeight: 300,
			addEventListener: (type: string, handler: (event: unknown) => void) => {
				handlers.set(type, [...(handlers.get(type) ?? []), handler])
			},
			removeEventListener: () => {},
			getBoundingClientRect: () => ({ top: 0 }),
		} as unknown as HTMLElement & { scrollHeight: number }
		const fire = (type: string, event: unknown): void => {
			for (const handler of handlers.get(type) ?? []) handler(event)
		}
		return { viewport, fire }
	}

	function stubBrowserWithResize(onResize: (callback: () => void) => void): void {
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
				constructor(callback: () => void) {
					onResize(callback)
				}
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

	const triggerClick = {
		target: {
			closest: (selector: string) =>
				selector === '[data-slot="collapsible-trigger"]' ? {} : null,
		},
	}

	it('点开折叠触发器后不再追底：点击位置不动，内容向下展开', () => {
		let notifyResize = (): void => {}
		stubBrowserWithResize((callback) => (notifyResize = callback))
		const { viewport, fire } = clickableViewport()
		const scroll = new TranscriptScroll({ viewport: () => viewport })
		scroll.attach(fakeContent(viewport), viewport)

		fire('click', triggerClick)
		viewport.scrollHeight = 1_400
		notifyResize()

		expect(viewport.scrollTop).toBe(120)
	})

	it('未点开时贴底跟随仍在：内容变高后追到底部', () => {
		let notifyResize = (): void => {}
		stubBrowserWithResize((callback) => (notifyResize = callback))
		const { viewport } = clickableViewport()
		const scroll = new TranscriptScroll({ viewport: () => viewport })
		scroll.attach(fakeContent(viewport), viewport)

		viewport.scrollHeight = 1_400
		notifyResize()

		expect(viewport.scrollTop).toBe(1_100)
	})
})
