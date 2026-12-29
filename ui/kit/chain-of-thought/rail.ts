// 思考链竖直导轨：整份列表共用一列图标，相邻图标之间由同一列的一段竖线连起来。
// 每一行的图标列从行顶拉伸到行底（含行内底部间距），in 段从行顶到图标上沿，
// out 段从图标下沿到行底；行与行之间不留外部间距，相邻两段就在行边界接成一条连续的线，
// 图标本身是线上的节点。
export type ChainRail = 'none' | 'in' | 'out' | 'both'

/** 由是否有上/下两段合成导轨段。 */
export function railOf(hasIn: boolean, hasOut: boolean): ChainRail {
	if (hasIn && hasOut) return 'both'
	if (hasIn) return 'in'
	if (hasOut) return 'out'
	return 'none'
}

/**
 * 顶层行（goal 折叠行与各焦点组）的导轨段。
 * above 表示列表上方还有一行（展开时头部那一行），此时首行也要向上连。
 */
export function chainRailAt(index: number, count: number, above = false): ChainRail {
	if (count < 1) return 'none'
	return railOf(index > 0 || above, index < count - 1)
}

/**
 * 焦点组里的子条目：每条向上接父行图标；
 * tail 表示本组是整表的最后一个节点，末条就在此收尾（只向上）。
 */
export function childRailAt(index: number, count: number, tail: boolean): ChainRail {
	return railOf(true, index < count - 1 || !tail)
}

/** 行下方接有展开内容时，本行必须有一段向下的线，否则父子之间会断开。 */
export function railWithOut(rail: ChainRail): ChainRail {
	return railHasOut(rail) ? rail : rail === 'in' ? 'both' : 'out'
}

export function railHasIn(rail: ChainRail): boolean {
	return rail === 'in' || rail === 'both'
}

export function railHasOut(rail: ChainRail): boolean {
	return rail === 'out' || rail === 'both'
}
