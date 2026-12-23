// 调度模型分区的参数草稿：每个模型各自一份，互不共用。
//
// 选项与默认值来自 model_utils.ts 的常量；这里只做纯状态变换，便于在 SSR
// 组件测试之外直接断言。字段目前仅 UI 展示，尚未接后端。

import {
	MODEL_CONFIG_DEFAULTS,
	MODEL_CONTEXT_OPTIONS,
	MODEL_EFFORT_LEVELS,
	MODEL_OUTPUT_OPTIONS,
} from './model_utils.js'
import { channelModelConfig, type ChannelModel } from '$api'

export interface ModelConfig {
	context_window: number
	output_max: number
	efforts: string[]
	capabilities: string[]
	contextChoice: string[]
	outputChoice: string[]
}

/** 模型参数面板可选的输入类型。 */
export const MODEL_CAPABILITY_VALUES = ['text', 'vision'] as const

/** 新模型的默认草稿：上下文 1m、输出 64k、思考 max、输入含图片。 */
export function defaultModelConfig(): ModelConfig {
	return {
		context_window: MODEL_CONFIG_DEFAULTS.context_window,
		output_max: MODEL_CONFIG_DEFAULTS.output_max,
		efforts: [...MODEL_CONFIG_DEFAULTS.efforts],
		capabilities: [...MODEL_CONFIG_DEFAULTS.capabilities],
		contextChoice: [String(MODEL_CONFIG_DEFAULTS.context_window)],
		outputChoice: [String(MODEL_CONFIG_DEFAULTS.output_max)],
	}
}

/** 已保存的数值对应的选项 chip：命中选项就用它，否则回落到自定义。 */
export function choiceForOption(value: number, options: readonly number[]): string {
	return options.includes(value) ? String(value) : 'custom'
}

/** 渠道模型条目 → 完整草稿：保存值覆盖默认值，选项 chip 由保存值反推。 */
export function configFromEntry(entry: ChannelModel): ModelConfig {
	const saved = channelModelConfig(entry)
	const config: ModelConfig = {
		...defaultModelConfig(),
		...saved,
		efforts: saved.efforts ?? [...MODEL_CONFIG_DEFAULTS.efforts],
		capabilities: saved.capabilities ?? [...MODEL_CONFIG_DEFAULTS.capabilities],
	}
	config.contextChoice = [choiceForOption(config.context_window, MODEL_CONTEXT_OPTIONS)]
	config.outputChoice = [choiceForOption(config.output_max, MODEL_OUTPUT_OPTIONS)]
	return config
}

/** 上下文选项变更：单选；再次点选当前项时清空（恢复默认样式），不改写已选数值。 */
export function applyContextChoice(config: ModelConfig, next: readonly string[]): void {
	const choice = next[0]
	config.contextChoice = choice ? [choice] : []
	if (choice && choice !== 'custom') config.context_window = Number(choice)
}

/** 输出上限选项变更：单选；再次点选当前项时清空（恢复默认样式），不改写已选数值。 */
export function applyOutputChoice(config: ModelConfig, next: readonly string[]): void {
	const choice = next[0]
	config.outputChoice = choice ? [choice] : []
	if (choice && choice !== 'custom') config.output_max = Number(choice)
}

/** 推理强度变更；至少保留一项（默认最高档 max）。 */
export function applyEfforts(config: ModelConfig, next: readonly string[]): void {
	config.efforts = next.length > 0 ? [...next] : [MODEL_EFFORT_LEVELS[MODEL_EFFORT_LEVELS.length - 1]]
}

/** 输入类型变更；至少保留一项（默认 text）。 */
export function applyCapabilities(config: ModelConfig, next: readonly string[]): void {
	config.capabilities = next.length > 0 ? [...next] : [MODEL_CAPABILITY_VALUES[0]]
}

/** 推理强度全选/取消全选。 */
export function toggleAllEfforts(config: ModelConfig): void {
	config.efforts =
		config.efforts.length === MODEL_EFFORT_LEVELS.length
			? [config.efforts[0] ?? MODEL_EFFORT_LEVELS[0]]
			: [...MODEL_EFFORT_LEVELS]
}

/** 输入类型全选/取消全选。 */
export function toggleAllCapabilities(config: ModelConfig): void {
	config.capabilities =
		config.capabilities.length === MODEL_CAPABILITY_VALUES.length
			? [config.capabilities[0] ?? MODEL_CAPABILITY_VALUES[0]]
			: [...MODEL_CAPABILITY_VALUES]
}

/** 卡片第二行摘要：上下文 · 能力 · 推理强度范围。 */
export function modelConfigSummary(config: ModelConfig): string {
	const context =
		config.context_window >= 1000000
			? `${Number((config.context_window / 1000000).toFixed(2))}m`
			: `${Math.round(config.context_window / 1000)}k`
	const parts = [context]
	if (config.capabilities.includes('text')) parts.push('text')
	if (config.capabilities.includes('vision')) parts.push('image')
	if (config.efforts.length > 0) {
		const first = config.efforts[0]
		const last = config.efforts[config.efforts.length - 1]
		parts.push(first === last ? first : `${first} · ${last}`)
	}
	return parts.join(' · ')
}

/** 上游模型筛选：按名称子串（不区分大小写）过滤。 */
export function filterFetchedModels(models: readonly string[], query: string): string[] {
	const q = query.trim().toLowerCase()
	if (!q) return [...models]
	return models.filter((id) => id.toLowerCase().includes(q))
}

/** 点击上游列表里的一个模型：已选的移除，未选的追加。 */
export function toggleFetchedModel(selected: readonly string[], id: string): string[] {
	if (selected.includes(id)) return selected.filter((item) => item !== id)
	return [...selected, id]
}

/** 上下文选项的展示文本（1000k → 1m，1020k → 1.02m）。 */
export function contextOptionLabel(value: number): string {
	return `${value / 1000}k`.replace('1000k', '1m').replace('1020k', '1.02m')
}

/** 输出上限选项的展示文本（64000 → 64k）。 */
export function outputOptionLabel(value: number): string {
	return `${Number((value / 1000).toFixed(2))}k`
}
