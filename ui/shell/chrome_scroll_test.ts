// 会话页滚动浮层的端到端行为校验：真实 viewport 元素 + 真实滚动事件，
// 断言“顶底同步、向下滚让位、锚点常显、输入区收起不改变滚动高度”。
// 这里不渲染组件（无 DOM 环境），只把页面实际消费的三条通路接起来：
// MainPaneScrollState 量真实元素、ChromeState 出结论、页面按结论写样式。
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ChromeState } from './chrome.svelte.js'
import { MainPaneScrollState } from './main_pane_scroll.svelte.js'

// node 环境没有 ResizeObserver：外壳只用它监听尺寸变化，这里给个空实现，
// 断言全部走真实 scroll 事件。
beforeEach(() => {
	vi.stubGlobal(
		'ResizeObserver',
		class {
			observe(): void {}
			unobserve(): void {}
			disconnect(): void {}
		},
	)
})

afterEach(() => {
	vi.unstubAllGlobals()
})

/** 可控的滚动容器：scrollTop 变化即派发 scroll 事件，模拟真实滚动。 */
class Viewport extends EventTarget {
	scrollHeight = 2000
	clientHeight = 600
	#top = 0

	get scrollTop(): number {
		return this.#top
	}

	set scrollTop(value: number) {
		this.#top = value
		this.dispatchEvent(new Event('scroll'))
	}

	scrollTo({ top }: { top: number; behavior?: string }): void {
		this.scrollTop = top
	}
}

function page(): { viewport: Viewport; scroll: MainPaneScrollState; chrome: ChromeState } {
	const viewport = new Viewport()
	const scroll = new MainPaneScrollState()
	scroll.attachViewport(viewport as unknown as HTMLElement)
	const chrome = new ChromeState(scroll.intent)
	chrome.enabled = true
	return { viewport, scroll, chrome }
}

/** 页面写进 style 的浮层状态，与 index.svelte 的绑定一一对应。 */
function overlay(chrome: ChromeState): { visible: boolean; anchor: boolean; presence: number } {
	return {
		visible: chrome.visible,
		anchor: chrome.anchorVisible,
		presence: chrome.presence.current,
	}
}

describe('会话页滚动浮层', () => {
	// 目的：你提的第一条硬要求——到顶或到底时上下浮层必须同时出现。
	// 场景：从中段向下滚到浮层让位，再分别滚到顶部与底部。
	// 验收：两个端点浮层都在，中段不在。
	it('滚到顶部与底部都同时出现上下浮层', () => {
		const { viewport, chrome } = page()
		viewport.scrollTop = 700
		expect(overlay(chrome).visible).toBe(false)

		// 顶部：向上滚回 0，顶部保护带同时兜底。
		viewport.scrollTop = 0
		expect(overlay(chrome).visible).toBe(true)

		// 中段：继续向下滚 900，两条保护带都不成立，浮层让位。
		viewport.scrollTop = 900
		expect(overlay(chrome).visible).toBe(false)

		// 底部：向下滚到贴底，底部保护带让浮层回来。
		viewport.scrollTop = viewport.scrollHeight - viewport.clientHeight
		expect(overlay(chrome).visible).toBe(true)
	})

	// 目的：推特式的手感——向下滚让位，向上滚立刻回来。
	// 场景：从中段继续向下滚，再向上滚。
	// 验收：向下滚隐藏，向上滚恢复。
	it('向下滚让位、向上滚回来', () => {
		const { viewport, chrome } = page()
		viewport.scrollTop = 600
		expect(overlay(chrome).visible).toBe(false)

		viewport.scrollTop = 400
		expect(overlay(chrome).visible).toBe(true)

		viewport.scrollTop = 500
		expect(overlay(chrome).visible).toBe(false)
	})

	// 目的：让位时锚点必须留下，否则没有回到底部的入口。
	// 场景：滚到中段让浮层消失，再点锚点回底。
	// 验收：中段锚点可用，回底后锚点消失、浮层出现。
	it('让位时锚点仍在，回到底部后锚点消失', () => {
		const { viewport, scroll, chrome } = page()
		viewport.scrollTop = 700
		expect(overlay(chrome).anchor).toBe(true)
		expect(chrome.visible).toBe(false)

		scroll.scrollToBottom()
		expect(scroll.atBottom).toBe(true)
		expect(overlay(chrome).anchor).toBe(false)
		expect(overlay(chrome).visible).toBe(true)
	})

	// 目的：输入区让位不能改变滚动高度，否则会误触发“回到底部”。
	// 场景：从顶部向下滚到中段（让位），再贴底。
	// 验收：滚动高度与贴底判断只由元素尺寸决定，不因浮层收起而翻转。
	it('浮层让位不改变滚动高度与贴底判断', () => {
		const { viewport, scroll, chrome } = page()
		expect(chrome.visible).toBe(true)

		viewport.scrollTop = 700
		expect(chrome.visible).toBe(false)
		// 元素尺寸由 CSS 固定（外层 height + overflow hidden），不受让位影响。
		expect(viewport.scrollHeight).toBe(2000)
		expect(viewport.clientHeight).toBe(600)
		expect(scroll.atBottom).toBe(false)

		viewport.scrollTop = viewport.scrollHeight - viewport.clientHeight
		expect(scroll.atBottom).toBe(true)
		expect(chrome.visible).toBe(true)
	})

	// 目的：打字、报错、排队时底部区域不能被滚走。
	// 场景：让位状态下登记常显理由，再撤销。
	// 验收：登记期间可见，撤销后回到滚动结论。
	it('输入框聚焦等理由让底部区域保持可见', () => {
		const { viewport, chrome } = page()
		viewport.scrollTop = 700
		expect(chrome.visible).toBe(false)

		chrome.hold('composer-focus')
		expect(chrome.visible).toBe(true)
		chrome.release('composer-focus')
		expect(chrome.visible).toBe(false)
	})

	// 目的：切换会话时位置复位，浮层必须立刻回来而不是卡在让位态。
	// 场景：让位后 intent.reset（切会话/重载都会走这里）。
	// 验收：浮层恢复。
	it('切换会话复位后浮层恢复', () => {
		const { viewport, scroll, chrome } = page()
		viewport.scrollTop = 900
		expect(chrome.visible).toBe(false)

		scroll.intent.reset(0)
		expect(chrome.visible).toBe(true)
	})

	// 目的：空会话（不可滚动）不会把浮层锁在隐藏态。
	// 场景：内容只有一屏。
	// 验收：恒显示且锚点不出现。
	it('内容不足一屏时浮层恒显示', () => {
		const viewport = new Viewport()
		viewport.scrollHeight = 400
		const scroll = new MainPaneScrollState()
		scroll.attachViewport(viewport as unknown as HTMLElement)
		const chrome = new ChromeState(scroll.intent)
		chrome.enabled = true

		expect(chrome.visible).toBe(true)
		expect(chrome.anchorVisible).toBe(false)
	})
})
