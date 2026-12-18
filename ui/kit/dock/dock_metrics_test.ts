import { describe, expect, it } from 'vitest'
import {
	BUMP_ITEM_PADDING_REM,
	DISC_MIN_REM,
	ITEM_SIZE_REM,
	bumpDiameter,
	discDiameter,
	localMarker,
	rootScale,
} from './dock_metrics.js'

/// 典型 root font-size：默认 16，浏览器「大号/特大号」字号设置给出的 20/26，
/// 以及文字缩放可能给出的 12。单位混用时这些值会让标记与子项脱节。
const UNITS = [12, 16, 20, 26]

const slotAt = (unit: number): number => ITEM_SIZE_REM * unit

describe('dock 标记尺寸', () => {
	it('圆盘始终覆盖住激活子项，且随子项一起放大', () => {
		for (const unit of UNITS) {
			const slot = slotAt(unit)
			// 普通子项：圆盘正好一个槽位，反色图标不会漏出圆盘
			expect(discDiameter(slot, unit)).toBe(slot)
			// 加大的槽位（dock 中央位）跟着加大
			expect(discDiameter(slot * 1.5, unit)).toBe(slot * 1.5)
			// 还没测到子项时退回一个槽位，而不是写死的 px
			expect(discDiameter(0, unit)).toBe(slot)
			expect(DISC_MIN_REM).toBe(ITEM_SIZE_REM)
		}
	})

	it('凸起按子项加单侧 1.25rem 等比放大', () => {
		for (const unit of UNITS) {
			const slot = slotAt(unit)
			expect(bumpDiameter(slot, unit)).toBeCloseTo(slot + 2 * BUMP_ITEM_PADDING_REM * unit, 6)
		}
	})

	it('字号变化时标记与子项的比例不变', () => {
		for (const unit of UNITS) {
			const slot = slotAt(unit)
			expect(discDiameter(slot, unit) / slot).toBe(1)
			expect(bumpDiameter(slot, unit) / slot).toBeCloseTo(
				1 + (2 * BUMP_ITEM_PADDING_REM * unit) / slot,
				6,
			)
		}
		// 同一 rem 基准下，任意单位都应给出同一个比例
		const ratios = UNITS.map((unit) => bumpDiameter(slotAt(unit), unit) / slotAt(unit))
		for (const ratio of ratios) expect(ratio).toBeCloseTo(ratios[0]!, 6)
	})
})

describe('dock 根节点缩放比', () => {
	const scaledBox = {
		rectWidth: 229 * 0.98,
		width: 229,
		boxSizing: 'border-box',
		paddingLeft: 4,
		paddingRight: 4,
		borderLeft: 0,
		borderRight: 0,
	}

	it('border-box 的 computed width 已是布局宽度', () => {
		expect(rootScale(scaledBox)).toBeCloseTo(0.98, 6)
	})

	it('content-box 把 padding 与 border 加回布局宽度', () => {
		expect(
			rootScale({
				...scaledBox,
				boxSizing: 'content-box',
				width: 219,
				borderLeft: 1,
				borderRight: 1,
			}),
		).toBeCloseTo(0.98, 6)
	})

	it('布局宽度缺失时退回 1，避免 NaN 污染标记', () => {
		expect(rootScale({ ...scaledBox, rectWidth: 0, width: 0 })).toBe(1)
	})
})

describe('dock 标记局部坐标', () => {
	// 布局：根左 100、宽 229；最后一个子项左 296、宽 36，局部中心 214。
	const root = { left: 100, width: 229 }
	const item = { left: 296, width: 36 }

	it('无变换时直接给出局部中心与子项宽度', () => {
		expect(localMarker(item, root, 1)).toEqual({ x: 214, size: 36 })
	})

	it.each([0.98, 0.8, 1.25])('祖先 scale=%f 时标记仍落在子项中心', (scale) => {
		// 视口 rect 整体缩放；left 按局部坐标消费，必须还原缩放前的值。
		const scaledRoot = { left: 100, width: root.width * scale }
		const scaledItem = {
			left: root.left + (item.left - root.left) * scale,
			width: item.width * scale,
		}
		const marker = localMarker(scaledItem, scaledRoot, scale)
		expect(marker.x).toBeCloseTo(214, 6)
		expect(marker.size).toBeCloseTo(36, 6)
	})

	it('缩放基准缺失时退回 1，不产生 NaN', () => {
		expect(localMarker(item, root, 0)).toEqual({ x: 214, size: 36 })
	})
})
