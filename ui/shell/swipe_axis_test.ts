import { describe, expect, it } from 'vitest'
import { decideSwipeAxis } from './swipe_axis.js'

describe('翻面手势方向', () => {
	it('横向主导时锁定横向', () => {
		expect(decideSwipeAxis(12, 8)).toBe('h')
	})

	it('略有竖向抖动时不急着放弃', () => {
		expect(decideSwipeAxis(11, 20)).toBeNull()
		expect(decideSwipeAxis(25, 22)).toBe('h')
	})

	it('竖向明显占优时让给滚动', () => {
		expect(decideSwipeAxis(8, 30)).toBe('v')
	})

	it('阈值内不判定', () => {
		expect(decideSwipeAxis(5, 5)).toBeNull()
	})
})
