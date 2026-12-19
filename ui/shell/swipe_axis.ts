// 横向翻面手势的方向判定。手指的抖动会让竖向位移先过阈值，
// 所以横向并列时仍算横向，只有竖向明显占优才把手势让给页面滚动。

export const SWIPE_START_PX = 10

export type SwipeAxis = 'h' | 'v'

export function decideSwipeAxis(dx: number, dy: number): SwipeAxis | null {
	const ax = Math.abs(dx)
	const ay = Math.abs(dy)
	if (ax > SWIPE_START_PX && ax >= ay) return 'h'
	if (ay > SWIPE_START_PX && ay > ax * 2) return 'v'
	return null
}
