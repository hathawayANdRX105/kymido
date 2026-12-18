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

	it('顶部保护带在 64px 内使顶栏可见', () => {
		const intent = new ScrollIntent()
		intent.reset(100)
		intent.update(175, 500)
		intent.update(165, 500)
		expect(intent.direction).toBe('up')
		expect(intent.headerVisible).toBe(false)

		intent.update(64, 500)
		expect(intent.direction).toBe('up')
		expect(intent.headerVisible).toBe(true)
	})

	it('顶部保护带在 up 方向下过滤 63/67px 边界振荡', () => {
		const intent = new ScrollIntent()
		intent.reset(100)
		intent.update(175, 500)
		intent.update(165, 500)
		expect(intent.direction).toBe('up')
		intent.update(63, 500)
		expect(intent.headerVisible).toBe(true)

		for (const top of [67, 63, 67, 63, 67]) {
			intent.update(top, 500)
			expect(intent.direction).toBe('up')
			expect(intent.headerVisible).toBe(true)
		}
	})

	it('底部保护带：距底 64px 内 dock 可见，4px 振荡不切换', () => {
		const intent = new ScrollIntent()
		intent.reset(0)
		intent.update(300, 500)
		expect(intent.dockVisible).toBe(false)

		// 距底 64px：进入保护带，dock 强制可见。
		intent.update(436, 500)
		expect(intent.dockVisible).toBe(true)
		// 4px 振荡跨过 64px 边界，但仍在迟滞带内，dock 不切换。
		for (const top of [434, 438, 434, 438, 434, 438]) {
			intent.update(top, 500)
			expect(intent.dockVisible).toBe(true)
		}
	})

	it('离开底部保护带后向下滚动时隐藏 Dock', () => {
		const intent = new ScrollIntent()
		intent.reset(0)

		intent.update(300, 500)
		expect(intent.dockVisible).toBe(false)
		// 436：距底 64px，保护带内，dock 可见。
		intent.update(436, 500)
		expect(intent.dockVisible).toBe(true)
		// 426：距底 74px，仍处于迟滞保护带，dock 可见。
		intent.update(426, 500)
		expect(intent.direction).toBe('up')
		expect(intent.dockVisible).toBe(true)
		// 425：距底 75px，保护带退出；向上时 dock 仍可见。
		intent.update(425, 500)
		expect(intent.dockVisible).toBe(true)
		// 435：向下 10px，距底 65px；保护带不重入，dock 隐藏。
		intent.update(435, 500)
		expect(intent.direction).toBe('down')
		expect(intent.dockVisible).toBe(false)
	})

	it('短页面中每个边缘保护带只保持对应栏位可见', () => {
		const intent = new ScrollIntent()
		intent.reset(0)
		// 距顶 25px、距底 75px：只有顶部保护带生效，方向仍报告 down。
		intent.update(25, 100)
		expect(intent.direction).toBe('down')
		expect(intent.headerVisible).toBe(true)
		expect(intent.dockVisible).toBe(false)
		// 移至 50px 后同时进入上下保护带，两栏都保持可见。
		intent.update(50, 100)
		expect(intent.direction).toBe('down')
		expect(intent.headerVisible).toBe(true)
		expect(intent.dockVisible).toBe(true)
	})

	it('不可滚动页面两栏始终可见且不报告方向', () => {
		const intent = new ScrollIntent()
		intent.update(0, 0)
		expect(intent.direction).toBeNull()
		expect(intent.headerVisible).toBe(true)
		expect(intent.dockVisible).toBe(true)
	})

	it('弹性越界被安全钳制，不产生虚假反向', () => {
		const intent = new ScrollIntent()
		intent.reset(0)
		intent.update(80, 500)
		expect(intent.direction).toBe('down')

		// 顶部回弹：钳制到 0，顶栏因保护带保持可见。
		intent.update(-30, 500)
		expect(intent.headerVisible).toBe(true)

		// 底部回弹：钳制到 max，dock 因保护带保持可见。
		intent.update(520, 500)
		expect(intent.dockVisible).toBe(true)
		intent.update(500, 500)
		expect(intent.dockVisible).toBe(true)
	})

	it('reset 重新锚定并清除方向，顶部保护带恢复', () => {
		const intent = new ScrollIntent()
		intent.reset(0)
		intent.update(300, 500)
		intent.update(100, 500)
		expect(intent.direction).toBe('up')

		intent.reset(250)
		expect(intent.direction).toBeNull()
		expect(intent.headerVisible).toBe(true)
		// 新锚点生效：不足 10px 不触发方向。
		intent.update(255, 500)
		expect(intent.direction).toBeNull()
		intent.update(261, 500)
		expect(intent.direction).toBe('down')
	})
})
