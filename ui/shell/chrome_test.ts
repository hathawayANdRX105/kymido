import { describe, expect, it } from 'vitest'
import { ScrollIntent } from '$helper/scroll_intent.svelte.js'
import { ChromeState } from './chrome.svelte.js'

/** 用窄屏判定搭一个启用态：手机视口下由外壳注入 `isMobile`。 */
function chrome(intent = new ScrollIntent()): ChromeState {
	const state = new ChromeState(intent, () => true)
	intent.reset(0)
	return state
}

describe('上下浮层可见性', () => {
	// 目的：桌面没有让位需求，可见性必须恒真。
	// 场景：未启用 chrome，滚动意图报告“向下滚”。
	// 验收：浮层仍显示；锚点与让位无关，离开底部即出现。
	it('未启用时浮层恒显示，锚点照常按贴底判断', () => {
		const state = new ChromeState(new ScrollIntent())
		state.intent.update(300, 500)
		expect(state.intent.chromeVisible).toBe(false)
		expect(state.visible).toBe(true)
		expect(state.anchorVisible).toBe(true)
	})

	// 目的：启用后浮层跟随滚动结论。
	// 场景：向下滚到中段，再向上滚。
	// 验收：向下滚隐藏，向上滚恢复。
	it('启用后向下滚隐藏、向上滚恢复', () => {
		const state = chrome()
		state.intent.update(300, 500)
		expect(state.visible).toBe(false)
		state.intent.update(200, 500)
		expect(state.visible).toBe(true)
	})

	// 目的：到顶或到底必须显示浮层，哪怕方向是向下。
	// 场景：从顶部向下滚到 60px（顶部保护带内），再滚到贴近底部。
	// 验收：两处都显示，且锚点按是否贴底独立判断。
	it('到顶与到底都显示浮层，锚点只看是否贴底', () => {
		const state = chrome()
		state.intent.update(60, 500)
		expect(state.intent.direction).toBe('down')
		expect(state.visible).toBe(true)
		expect(state.anchorVisible).toBe(true)

		state.intent.update(460, 500)
		expect(state.intent.atBottom).toBe(true)
		expect(state.visible).toBe(true)
		expect(state.anchorVisible).toBe(false)
	})

	// 目的：浮层让位时锚点依然可点，这是“能一键回到底部”的前提。
	// 场景：向下滚到中段让浮层隐藏。
	// 验收：可见性为假，锚点仍为真。
	it('浮层让位时锚点仍然可用', () => {
		const state = chrome()
		state.intent.update(300, 500)
		expect(state.visible).toBe(false)
		expect(state.anchorVisible).toBe(true)
	})

	// 目的：页面登记的理由要能强制底部常显。
	// 场景：向下滚到中段后登记 / 撤销。
	// 验收：登记期间显示，撤销后隐藏。
	it('登记的常显理由覆盖滚动结论', () => {
		const state = chrome()
		state.intent.update(300, 500)
		expect(state.visible).toBe(false)

		state.hold('composer-focus')
		expect(state.visible).toBe(true)
		// 重复登记不叠加。
		state.hold('composer-focus')
		state.release('composer-focus')
		expect(state.visible).toBe(false)
		// 撤销尚未登记的理由静默忽略。
		state.release('composer-queue')
		expect(state.visible).toBe(false)
	})

	// 目的：多个理由互相独立。
	// 场景：同时登记错误与排队，只撤销其中一个。
	// 验收：仍显示，全部撤销后才隐藏。
	it('多个常显理由独立', () => {
		const state = chrome()
		state.intent.update(300, 500)

		state.hold('composer-error')
		state.hold('composer-queue')
		state.release('composer-error')
		expect(state.visible).toBe(true)
		state.release('composer-queue')
		expect(state.visible).toBe(false)
	})

	// 目的：切换会话后意图复位不应把浮层卡在隐藏态。
	// 场景：向下滚隐藏后再 reset。
	// 验收：复位后浮层恢复显示。
	it('reset 后浮层恢复显示', () => {
		const state = chrome()
		state.intent.update(300, 500)
		expect(state.visible).toBe(false)

		state.intent.reset(0)
		expect(state.visible).toBe(true)
	})

	// 目的：不可滚动页面（空会话）两块浮层都必须在。
	// 场景：max 为 0。
	// 验收：显示且没有方向。
	it('不可滚动页面恒显示', () => {
		const state = chrome()
		state.intent.update(0, 0)
		expect(state.intent.direction).toBeNull()
		expect(state.visible).toBe(true)
		expect(state.anchorVisible).toBe(false)
	})

	// 目的：让位只在窄屏启用，宽屏不跟滚动跳。
	// 场景：先启用并向下滚隐藏，再切成桌面（禁用）。
	// 验收：浮层立即恢复，锚点仍按贴底判断。
	it('禁用后立即恢复显示', () => {
		let mobile = true
		const state = new ChromeState(new ScrollIntent(), () => mobile)
		state.intent.reset(0)
		state.intent.update(300, 500)
		expect(state.visible).toBe(false)
		mobile = false
		expect(state.visible).toBe(true)
		expect(state.anchorVisible).toBe(true)
	})
})
