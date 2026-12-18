// chart — 所有控制台图表共用的序列调色板。
//
// 颜色只从主题取，绝不写字面量：五个 `--chart-*` 令牌循环使用，
// 并轻微混入前景色，使饱和色永不会与中性的卡片风格冲突。
// 前景色占比保持很小：浅色预设的前景接近纯黑，
// 因此混合比例再高就会把浅色主题下的每条序列
// 都变成藏青/棕的浑浊色。

const SERIES_TOKENS = 5

/** `index` 对应的序列色：第 n 个 `--chart-*` 令牌，并朝前景色轻微降饱和。 */
export function chartSeriesColor(index: number): string {
	const token = `--chart-${(index % SERIES_TOKENS) + 1}`
	return `color-mix(in oklab, var(${token}) 82%, var(--foreground))`
}