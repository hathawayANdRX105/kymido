import { describe, expect, it } from 'vitest'
import { resolveTabTarget, tabDragOffset } from './model_tabs.js'

const WIDTH = 400

describe('模型菜单 tab 横向拖拽', () => {
	it('页内 1:1 跟手，越过两端静止位后收益递减', () => {
		expect(tabDragOffset(0, -120, WIDTH)).toBe(-120)
		expect(tabDragOffset(0, 120, WIDTH)).toBeLessThan(120)
		expect(tabDragOffset(2, -120, WIDTH)).toBeGreaterThan(-120)
		expect(tabDragOffset(2, 120, WIDTH)).toBe(120)
	})

	it('慢拖不过阈值回到原页，越过阈值翻页', () => {
		expect(resolveTabTarget(0, -80, WIDTH, 0, 500)).toBe(0)
		expect(resolveTabTarget(0, -120, WIDTH, 0, 500)).toBe(1)
		expect(resolveTabTarget(1, 120, WIDTH, 0, 500)).toBe(0)
		expect(resolveTabTarget(1, -120, WIDTH, 0, 500)).toBe(2)
	})

	it('快甩要走过一小段才翻页，停下再松手不算甩动', () => {
		expect(resolveTabTarget(0, -30, WIDTH, -1.2, 0)).toBe(1)
		expect(resolveTabTarget(0, -10, WIDTH, -1.2, 0)).toBe(0)
		expect(resolveTabTarget(0, -30, WIDTH, -1.2, 500)).toBe(0)
	})
})
