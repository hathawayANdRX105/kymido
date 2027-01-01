import { describe, expect, it } from 'vitest'
import type { Snippet } from 'svelte'
import { DetailState, type DetailView } from './detail.svelte.js'

// 这里不渲染正文，状态只需要保住引用。
const body = (() => {}) as unknown as Snippet<[]>

function view(id: string): DetailView {
	return { id, title: `title ${id}`, content: body }
}

class ScrollViewport extends EventTarget {
	scrollTop = 0
	scrollHeight = 500
	clientHeight = 100
}

describe('detail pane state', () => {
	// 目的：点击记录既选中它，也打开面板。
	// 场景：从页面列表调用 show()。
	// 验收：面板打开且记录被保留。
	it('shows the record and opens the pane', () => {
		const detail = new DetailState()
		detail.show(view('channel-1'))
		expect(detail.open).toBe(true)
		expect(detail.view?.id).toBe('channel-1')
	})

	// 目的：移动端左滑手势要能把记录拉回来。
	// 场景：展示过记录后调用 close()。
	// 验收：面板关闭，记录仍保留。
	it('keeps the held record after closing', () => {
		const detail = new DetailState()
		detail.show(view('channel-1'))
		detail.close()
		expect(detail.open).toBe(false)
		expect(detail.view?.id).toBe('channel-1')
	})

	// 目的：首次进入可以在没有记录时打开面板。
	// 场景：未调用 show() 直接 openPane()。
	// 验收：面板打开且没有记录，渲染空状态说明。
	it('opens the pane without a record on first entry', () => {
		const detail = new DetailState()
		detail.openPane()
		expect(detail.open).toBe(true)
		expect(detail.view).toBeNull()
	})
	// 目的：移动端详情面板的滚动意图驱动头部显隐（详情打开时 dock 不渲染）。
	// 场景：详情正文向下、向上滚动并最终回到顶部。
	// 验收：intent 依次报告 down、up；向下滚时头部让位，
	// 向上滚恢复，回到顶部后因顶部保护带保持可见。
	it('tracks the detail viewport scroll direction', () => {
		const detail = new DetailState()
		const viewport = new ScrollViewport()
		const detach = detail.attachViewport(viewport as unknown as HTMLElement)

		viewport.scrollTop = 110
		viewport.dispatchEvent(new Event('scroll'))
		expect(detail.intent.direction).toBe('down')
		expect(detail.intent.chromeVisible).toBe(false)

		viewport.scrollTop = 100
		viewport.dispatchEvent(new Event('scroll'))
		expect(detail.intent.direction).toBe('up')
		expect(detail.intent.chromeVisible).toBe(true)

		viewport.scrollTop = 0
		viewport.dispatchEvent(new Event('scroll'))
		expect(detail.intent.direction).toBe('up')
		expect(detail.intent.chromeVisible).toBe(true)
		detach()
	})

	// 目的：detach 之后不再响应滚动事件，意图状态冻结。
	// 场景：attach 后滚动产生方向，再 detach 并继续派发 scroll。
	// 验收：detach 后 direction 与可见性不再变化。
	it('stops tracking after detach', () => {
		const detail = new DetailState()
		const viewport = new ScrollViewport()
		const detach = detail.attachViewport(viewport as unknown as HTMLElement)

		viewport.scrollTop = 110
		viewport.dispatchEvent(new Event('scroll'))
		expect(detail.intent.direction).toBe('down')
		detach()

		viewport.scrollTop = 0
		viewport.dispatchEvent(new Event('scroll'))
		expect(detail.intent.direction).toBe('down')
	})

	// 目的：正文 snippet 归产出它的页面所有。
	// 场景：保留记录时发生路由变化。
	// 验收：clear() 同时清掉记录与打开标志。
	it('drops the held record when the page goes away', () => {
		const detail = new DetailState()
		detail.show(view('channel-1'))
		detail.clear()
		expect(detail.open).toBe(false)
		expect(detail.view).toBeNull()
	})
})
