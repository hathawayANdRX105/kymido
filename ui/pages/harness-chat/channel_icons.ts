// 渠道图标保留稳定的设置键；展示一律走 icon 家的 LLM 图标。
// 预设优先使用具体模型标记，也允许直接保存厂商回退标记。
import { NO_LOGO, parseLlmIconName, type LlmIconName } from '$ui/icon/index.js'

export interface ChannelIconPreset {
	id: string
	icon: LlmIconName
	title: string
}

export const channelIconPresets: ChannelIconPreset[] = [
	{ id: 'gpt', icon: 'gpt', title: 'OpenAI GPT' },
	{ id: 'claude', icon: 'claude', title: 'Anthropic Claude' },
	{ id: 'gemini', icon: 'gemini', title: 'Google Gemini' },
	{ id: 'deepseek', icon: 'deepseek', title: 'DeepSeek' },
	{ id: 'glm', icon: 'glm', title: '智谱 GLM' },
	{ id: 'qwen', icon: 'qwen', title: 'Qwen' },
	{ id: 'kimi', icon: 'kimi', title: 'Kimi' },
	{ id: 'llama', icon: 'llama', title: 'Meta Llama' },
	{ id: 'mistral', icon: 'mistral', title: 'Mistral' },
	{ id: 'grok', icon: 'grok', title: 'xAI Grok' },
	{ id: 'minimax', icon: 'minimax', title: 'MiniMax' },
	{ id: 'doubao', icon: 'doubao', title: '豆包' },
	{ id: 'hunyuan', icon: 'hunyuan', title: '腾讯混元' },
	{ id: 'ernie', icon: 'wenxin', title: '百度文心' },
	{ id: 'yi', icon: 'yi', title: '零一 Yi' },
	{ id: 'baichuan', icon: 'baichuan', title: '百川' },
	{ id: 'step', icon: 'step', title: '阶跃 Step' },
	{ id: 'nova', icon: 'nova', title: 'Amazon Nova' },
	{ id: 'command', icon: 'command', title: 'Cohere Command' },
	{ id: 'jamba', icon: 'jamba', title: 'AI21 Jamba' },
	{ id: 'sonar', icon: 'sonar', title: 'Perplexity Sonar' },
	{ id: 'local', icon: 'local', title: 'Local' },
	{ id: 'custom', icon: 'none', title: 'Custom' },
]
/// 图标名就是渠道稳定键：模型标记与厂商回退标记都可直接落库。
/// 非法名称归到占位项。
export function channelIdForIcon(name: string): string {
	return parseLlmIconName(name) ?? NO_LOGO
}

/// 渠道稳定键 -> 选择器显示的 LLM 图标名；占位项保持 `none`，未知键按序号回退。
export function channelIconFor(icon: string | undefined, index: number): LlmIconName {
	const saved = parseLlmIconName(icon)
	if (saved) return saved
	return resolveChannelPreset(icon, index).icon
}

/** 完整预设（稳定设置键 + LLM 图标），需要渲染模型标记时使用。 */
export function resolveChannelPreset(icon: string | undefined, index: number): ChannelIconPreset {
	const preset = channelIconPresets.find((item) => item.id === icon)
	if (preset) return preset
	const saved = parseLlmIconName(icon)
	if (saved) return { id: saved, icon: saved, title: saved }
	return channelIconPresets[index % channelIconPresets.length]!
}
