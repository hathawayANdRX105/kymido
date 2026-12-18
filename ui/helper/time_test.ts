import { describe, expect, it } from 'vitest'
import { dayWindow } from './time.js'

describe('dayWindow UTC 日窗口', () => {
	// Purpose：查询与展示消费方共用同一套 UTC 区间计算。
	// Scenario：一个以固定账本锚点结尾的七日区间。
	// Acceptance：当前窗口与紧邻的上一窗口不重叠。
	it('从锚点推导当前与上一周期边界', () => {
		expect(dayWindow('2026-11-02', 7)).toEqual({
			from: '2026-10-27',
			to: '2026-11-02',
			previousFrom: '2026-10-20',
			previousTo: '2026-10-26',
		})
	})
})
