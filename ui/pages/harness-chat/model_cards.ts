// 模型菜单的卡片数据：模型 tab 汇总 combo（别名）与渠道内部模型，
// combo tab 只取 combo。卡片副标题是「渠道省略名 + id」。
import {
	channelModelAlias,
	channelModelUpstream,
	type ChannelDto,
	type HarnessChannelView,
	type HarnessModelView,
} from '$api'
import { compactBaseUrl, truncateLabel } from './channel_url.js'
import { modelConfigFields } from './view_model.js'
import { matchLlmIcon, DEFAULT_ICON_RULES, type LlmIconRule } from '$ui/pages/relay-channels/icon_rules.js'
import type { LlmIconName } from '$ui/icon/index.js'

export interface ModelCard {
	id: string
	/** 展示在卡片右上角的来源 id（数字 key 的字符串形式）。 */
	sourceId: string
	name: string
	subtitle: string
	/** 按名称相似度匹配出的 LLM 图标（规则：去中文/分隔符、全小写）。 */
	icon: LlmIconName
	kind: 'combo' | 'channel'
	/** combo 卡片保留来源分组与模型，用于选中逻辑；渠道内部模型暂为 null。 */
	source: { key: string; model: HarnessModelView } | null
}

export function shortChannelId(key: string): string {
	return key.slice(-4)
}

export function buildModelCards(
	groups: readonly HarnessChannelView[],
	configuredChannels: readonly ChannelDto[],
	rules: readonly LlmIconRule[] = DEFAULT_ICON_RULES,
): ModelCard[] {
	const cards: ModelCard[] = []
	for (const group of groups) {
		for (const model of group.models) {
			const baseUrl = model.base_url || group.base_url
			const sourceKey = model.source_key || group.key
			cards.push({
				id: `combo:${sourceKey}:${model.model}`,
				sourceId: sourceKey,
				name: model.alias || model.model,
				subtitle: model.channel_name
					? truncateLabel(model.channel_name)
					: truncateLabel(compactBaseUrl(baseUrl)),
				icon: matchLlmIcon(null, model.alias || model.model, rules),
				kind: 'combo',
				source: { key: group.key, model },
			})
		}
	}
	for (const channel of configuredChannels) {
		for (const entry of channel.models ?? []) {
			const name = channelModelAlias(entry) || channelModelUpstream(entry)
			if (!name) continue
			const model: HarnessModelView = {
				model: name,
				alias: name,
				...modelConfigFields(entry),
				supports_text: true,
				configured: false,
				base_url: channel.base_url,
				source_key: channel.key,
				channel_name: channel.name,
			}
			cards.push({
				id: `channel:${channel.key}:${name}`,
				sourceId: channel.key,
				name,
				subtitle: truncateLabel(channel.name),
				icon: matchLlmIcon(null, name, rules),
				kind: 'channel',
				source: { key: channel.key, model },
			})
		}
	}
	return cards
}
