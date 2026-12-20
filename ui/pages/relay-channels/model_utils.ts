// 调度模型分区的纯逻辑：缺失判断、上游结果合并与清理。
//
// 从 channel_models_panel.svelte 抽出，便于在 SSR 组件测试之外
// 直接断言这些集合操作的真实结果。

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
