import { describe, expect, it } from 'vitest'
import { ScrollIntent } from './scroll_intent.svelte.js'

describe('滚动意图', () => {
	it('慢速滚动逐帧累计，达到 10px 才判定方向', () => {
		const intent = new ScrollIntent()
		intent.reset(100)

		intent.update(102, 500)
		intent.update(105, 500)
		intent.update(109, 500)
		expect(intent.direction).toBeNull()
		intent.update(110, 500)
		expect(intent.direction).toBe('down')
	})

	it('反向抖动以最近方向极值起算，10px 才反转方向', () => {
		const intent = new ScrollIntent()
		intent.reset(100)
		intent.update(110, 500)
		expect(intent.direction).toBe('down')

		// 自极值 110 回撤 6px：低于阈值，方向保持 down。
		intent.update(104, 500)
		expect(intent.direction).toBe('down')
		// 回撤达到 10px：方向翻转为 up，极值重置为 100。
		intent.update(100, 500)
		expect(intent.direction).toBe('up')
		// 继续同向累计；反向不足 10px 不反转。
		intent.update(90, 500)
		expect(intent.direction).toBe('up')
		intent.update(99, 500)
		expect(intent.direction).toBe('up')
		// 自极值 90 回升 10px 才恢复 down。
		intent.update(100, 500)
		expect(intent.direction).toBe('down')
	})

	it('顶部保护带在 64px 内成立，向下滚时浮层仍可见', () => {
		const intent = new ScrollIntent()
		intent.reset(100)
		intent.update(175, 500)
		intent.update(165, 500)
		expect(intent.direction).toBe('up')
		expect(intent.chromeVisible).toBe(true)

		// 向下滚离开顶部；175 处两条保护带都不成立。
		intent.update(180, 500)
		expect(intent.atTop).toBe(false)
		expect(intent.chromeVisible).toBe(false)

		// 回到 64px：顶部保护带生效。
		intent.update(64, 500)
		expect(intent.atTop).toBe(true)
		expect(intent.chromeVisible).toBe(true)
	})

	it('顶部保护带在 63/67px 边界振荡时保持成立', () => {
		const intent = new ScrollIntent()
		intent.reset(0)
		intent.update(175, 500)
		expect(intent.atTop).toBe(false)
		intent.update(167, 500)
		expect(intent.atTop).toBe(false)

		// 63px 进入保护带；随后 4px 振荡不越过 74px 退出线，保护带保持成立。
		for (const top of [63, 67, 63, 67, 63]) {
			intent.update(top, 500)
			expect(intent.atTop).toBe(true)
		}
	})

	it('底部保护带：距底 64px 内成立，4px 振荡不切换', () => {
		const intent = new ScrollIntent()
		intent.reset(0)
		intent.update(300, 500)
		expect(intent.atBottom).toBe(false)

		// 距底 64px：进入保护带。
		intent.update(436, 500)
		expect(intent.atBottom).toBe(true)
		// 4px 振荡跨过 64px 边界，但仍在迟滞带内，不切换。
		for (const top of [434, 438, 434, 438, 434, 438]) {
			intent.update(top, 500)
			expect(intent.atBottom).toBe(true)
		}
	})

	it('离开底部保护带后向下滚隐藏浮层', () => {
		const intent = new ScrollIntent()
		intent.reset(0)

		intent.update(300, 500)
		expect(intent.chromeVisible).toBe(false)
		// 436：距底 64px，保护带内，浮层可见。
		intent.update(436, 500)
		expect(intent.chromeVisible).toBe(true)
		// 426：距底 74px，仍处于迟滞保护带，浮层可见。
		intent.update(426, 500)
		expect(intent.direction).toBe('up')
		expect(intent.chromeVisible).toBe(true)
		// 425：距底 75px，保护带退出；向上时浮层仍可见。
		intent.update(425, 500)
		expect(intent.chromeVisible).toBe(true)
		// 435：向下 10px，距底 65px；保护带不重入，浮层隐藏。
		intent.update(435, 500)
		expect(intent.direction).toBe('down')
		expect(intent.chromeVisible).toBe(false)
	})

	it('任意边缘保护带都让上下浮层一起可见', () => {
		const intent = new ScrollIntent()
		intent.reset(0)
		// 距顶 25px、距底 75px：只有顶部保护带生效，方向仍报告 down。
		intent.update(25, 100)
		expect(intent.direction).toBe('down')
		expect(intent.atTop).toBe(true)
		expect(intent.atBottom).toBe(false)
		expect(intent.chromeVisible).toBe(true)
		// 移至 50px 后同时进入上下保护带。
		intent.update(50, 100)
		expect(intent.direction).toBe('down')
		expect(intent.atTop).toBe(true)
		expect(intent.atBottom).toBe(true)
		expect(intent.chromeVisible).toBe(true)
	})

	it('不可滚动页面浮层始终可见且不报告方向', () => {
		const intent = new ScrollIntent()
		intent.update(0, 0)
		expect(intent.direction).toBeNull()
		expect(intent.atTop).toBe(true)
		expect(intent.atBottom).toBe(true)
		expect(intent.chromeVisible).toBe(true)
	})

	it('弹性越界被安全钳制，不产生虚假反向', () => {
		const intent = new ScrollIntent()
		intent.reset(0)
		intent.update(80, 500)
		expect(intent.direction).toBe('down')
		expect(intent.chromeVisible).toBe(false)

		// 顶部回弹：钳制到 0，顶部保护带让浮层恢复。
		intent.update(-30, 500)
		expect(intent.atTop).toBe(true)
		expect(intent.chromeVisible).toBe(true)

		// 底部回弹：钳制到 max，底部保护带让浮层保持可见。
		intent.update(520, 500)
		expect(intent.atBottom).toBe(true)
		expect(intent.chromeVisible).toBe(true)
		intent.update(500, 500)
		expect(intent.chromeVisible).toBe(true)
	})

	it('reset 重新锚定并清除方向，浮层恢复可见', () => {
		const intent = new ScrollIntent()
		intent.reset(0)
		intent.update(300, 500)
		expect(intent.chromeVisible).toBe(false)
		intent.update(100, 500)
		expect(intent.direction).toBe('up')
		expect(intent.chromeVisible).toBe(true)

		intent.update(300, 500)
		expect(intent.chromeVisible).toBe(false)
		intent.reset(250)
		expect(intent.direction).toBeNull()
		expect(intent.chromeVisible).toBe(true)
		// 新锚点生效：不足 10px 不触发方向。
		intent.update(255, 500)
		expect(intent.direction).toBeNull()
		intent.update(261, 500)
		expect(intent.direction).toBe('down')
	})
})
