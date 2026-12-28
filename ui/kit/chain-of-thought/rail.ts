// 思考链竖直导轨：同一列相邻图标的连线。
// 每个步骤的图标列从行顶拉伸到行底；in 段从行顶连到图标上沿，out 段从图标下沿连到行底。
// 列表两项之间不留外部间距（间距放在步骤内容列的底部内边距里），相邻两段就在行边界接成一条连续的线。
export type ChainRail = 'none' | 'in' | 'out' | 'both'

/**
 * 列表第 index 项（共 count 项）应画的导轨段。
 * 每一项都与相邻项相连：首项只有 out、末项只有 in、中间是 both；单项不画线。
 */
export function chainRailAt(index: number, count: number): ChainRail {
	if (count < 2) return 'none'
	if (index === 0) return 'out'
	if (index === count - 1) return 'in'
	return 'both'
}

export function railHasIn(rail: ChainRail): boolean {
	return rail === 'in' || rail === 'both'
}

export function railHasOut(rail: ChainRail): boolean {
	return rail === 'out' || rail === 'both'
}
