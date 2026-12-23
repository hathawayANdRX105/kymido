// 调度模型分区的纯逻辑：缺失判断、上游结果合并、清理与模型参数选项。
//
// 从 channel_models_panel.svelte 抽出，便于在 SSR 组件测试之外
// 直接断言这些集合操作与选项常量的真实结果。

/** 模型参数面板可选的推理强度档位（由弱到强，不含 ultra）。 */
export const MODEL_EFFORT_LEVELS = ['low', 'medium', 'high', 'xhigh', 'max'] as const

/** 模型参数面板的上下文窗口选项。 */
export const MODEL_CONTEXT_OPTIONS = [64000, 128000, 256000, 262000, 500000, 1000000, 1020000] as const

/** 模型参数面板的单次最多输出选项（含 64k）。 */
export const MODEL_OUTPUT_OPTIONS = [1000, 2000, 3620, 4000, 8000, 16000, 32000, 64000] as const

/** 模型参数面板的默认草稿值。 */
export interface ModelConfigDefaults {
	context_window: number
	output_max: number
	efforts: string[]
	capabilities: string[]
}

/** 模型参数默认值：上下文 1m、单次输出 64k、推理强度 max、输入含图片。 */
export const MODEL_CONFIG_DEFAULTS: ModelConfigDefaults = {
	context_window: 1000000,
	output_max: 64000,
	efforts: ['max'],
	capabilities: ['text', 'vision'],
}

/** 模型是否不在上游：外部指定的缺失集合优先；否则只在拉取成功后比较。 */
export function isMissingModel(
	id: string,
	missingModels: readonly string[] | null,
	hasFetched: boolean,
	fetched: readonly string[],
): boolean {
	if (missingModels !== null) return missingModels.includes(id)
	return hasFetched && !fetched.includes(id)
}

/** 合并上游返回的模型：保留原顺序，只追加尚未选中的 id。 */
export function mergeFetchedModels(
	selected: readonly string[],
	upstream: readonly string[],
): string[] {
	const next = [...selected]
	for (const id of upstream) {
		if (!next.includes(id)) next.push(id)
	}
	return next
}

/** 清理缺失模型：只保留上游返回的项，并保持原顺序。 */
export function keepFetchedModels(
	selected: readonly string[],
	fetched: readonly string[],
): string[] {
	return selected.filter((id) => fetched.includes(id))
}
