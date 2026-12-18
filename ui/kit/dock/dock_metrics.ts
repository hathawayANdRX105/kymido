// dock 标记尺寸：胶囊、子项、间距全在 rem 世界，标记尺寸必须以同一个 rem
// 基准换算。写死 px 会在 root font-size 非 16px 时脱节——圆盘小于子项会让激活
// 图标的反色漏出圆盘，大于子项又会冲出胶囊。
//
// 单位基准由 DockState.measureAll 测出（root font-size），随 resize / 结构变化
// 刷新；这里只做纯换算，便于单独验证比例。
/** 一个 dock 子项的高/宽（Tailwind size-9）。 */
export const ITEM_SIZE_REM = 2.25

/** 激活圆盘的最小直径：一个子项，保证反色图标不漏出圆盘。 */
export const DISC_MIN_REM = ITEM_SIZE_REM

/** 悬停凸起的最小直径。 */
export const BUMP_MIN_REM = 4

/** 凸起在子项四周留出的空隙（单侧）。 */
export const BUMP_ITEM_PADDING_REM = 1.25

/** 圆盘直径：不小于一个子项；子项加大（中央槽位）时跟着加大。 */
export function discDiameter(itemWidth: number, unitPx: number): number {
	return Math.max(DISC_MIN_REM * unitPx, itemWidth)
}

/** 凸起直径：子项四周留 BUMP_ITEM_PADDING_REM，整体不小于 BUMP_MIN_REM。 */
export function bumpDiameter(itemWidth: number, unitPx: number): number {
	return Math.max(
		BUMP_MIN_REM * unitPx,
		itemWidth + 2 * BUMP_ITEM_PADDING_REM * unitPx,
	)
}

/** 根节点视口宽度与未变换布局宽度的输入；padding/border 仅 content-box 计入。 */
export type RootBoxMetrics = {
	rectWidth: number
	width: number
	boxSizing: string
	paddingLeft: number
	paddingRight: number
	borderLeft: number
	borderRight: number
}

/** 从根节点的视口 rect 与布局样式求出实际缩放比；布局宽度缺失时退回 1。 */
export function rootScale(box: RootBoxMetrics): number {
	const layoutWidth =
		box.boxSizing === 'border-box'
			? box.width
			: box.width + box.paddingLeft + box.paddingRight + box.borderLeft + box.borderRight
	return layoutWidth > 0 ? box.rectWidth / layoutWidth : 1
}

/** 子项相对 dock 根节点的局部中心与宽度。
 *
 * getBoundingClientRect 返回视口坐标，包含祖先 transform/zoom 的缩放；而
 * bump/圆盘的 left 按局部 CSS 像素定位。MotionSwap 入场时 wrapper 从
 * scale(0.98) 升到 1，直接拿视口 delta 当 left 会让标记永久缩小 2%——越靠
 * 右偏得越多。先除以根节点的实际缩放比，把测量值还原成局部坐标。
 */
export function localMarker(
	item: { left: number; width: number },
	root: { left: number; width: number },
	rootScale: number,
): { x: number; size: number } {
	const scale = rootScale > 0 ? rootScale : 1
	return {
		x: (item.left - root.left + item.width / 2) / scale,
		size: item.width / scale,
	}
}
