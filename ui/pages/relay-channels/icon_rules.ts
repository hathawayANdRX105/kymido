// LLM 图标匹配规则：模型名 → 图标的相似度匹配，规则本身来自预设（可积累）。
//
// 规则存预设 kind = 'llm.icon_rules'，body 是 JSON 数组：
//   [{ "icon": "deepseek", "tokens": ["deepseek", "ds", "深度求索"] }, ...]
// 匹配口径（与用户预期一致）：先去中文与分隔符（_、空格归一成 -）、全小写，
// 再比对；词元即模型型号的「相似写法」，因此 deepseek / ds / DeepSeek / DS
// 都命中同一个图标，deepseek-v3 这类带型号后缀的名字也按词元边界命中。
// 预设规则排在内置默认规则之前：抽屉里积累的规则优先，内置表只作离线兜底。
import { parseLlmIconName, type LlmIconName } from '$ui/icon/catalog.js'

/** 一条匹配规则：命中 token（归一后匹配）→ 使用哪个图标。 */
export interface LlmIconRule {
	icon: LlmIconName
	tokens: string[]
}

/** 模型名/厂商归一：去中文与全角标点、分隔符归一成 -、全小写。 */
export function normalizeToken(value: string): string {
	return value
		.toLowerCase()
		.replace(/[㐀-䶿一-鿿豈-﫿]/g, '')
		.replace(/[^a-z0-9.]+/g, '-')
		.replace(/^-+|-+$/g, '')
}

/** 内置默认规则：常用模型族的简写/别名，预设规则之外的兜底。 */
export const DEFAULT_ICON_RULES: readonly LlmIconRule[] = [
	{ icon: 'deepseek', tokens: ['deepseek', 'ds'] },
	{ icon: 'gpt', tokens: ['gpt', 'openai', 'chatgpt'] },
	{ icon: 'claude', tokens: ['claude', 'anthropic', 'sonnet', 'opus', 'haiku'] },
	{ icon: 'gemini', tokens: ['gemini', 'bard', 'gemma'] },
	{ icon: 'qwen', tokens: ['qwen', 'tongyi', 'qwq'] },
	{ icon: 'glm', tokens: ['glm', 'chatglm', 'zhipu', 'z-ai'] },
	{ icon: 'kimi', tokens: ['kimi', 'moonshot'] },
	{ icon: 'grok', tokens: ['grok', 'xai'] },
	{ icon: 'llama', tokens: ['llama', 'meta'] },
	{ icon: 'mistral', tokens: ['mistral', 'mixtral', 'ministral'] },
	{ icon: 'yi', tokens: ['yi'] },
	{ icon: 'doubao', tokens: ['doubao', 'seed'] },
	{ icon: 'hunyuan', tokens: ['hunyuan'] },
	{ icon: 'wenxin', tokens: ['ernie', 'wenxin'] },
	{ icon: 'phi', tokens: ['phi'] },
	{ icon: 'deepseek', tokens: ['深度求索'] },
]

/** 规则 JSON 解析：容忍坏 JSON / 非数组 / 缺字段，坏条目直接丢弃。 */
export function parseIconRules(raw: string): LlmIconRule[] {
	if (!raw.trim()) return []
	let parsed: unknown
	try {
		parsed = JSON.parse(raw)
	} catch {
		return []
	}
	if (!Array.isArray(parsed)) return []
	const rules: LlmIconRule[] = []
	for (const entry of parsed) {
		if (!entry || typeof entry !== 'object' || Array.isArray(entry)) continue
		const record = entry as Record<string, unknown>
		const icon = parseLlmIconName(record.icon)
		if (!icon || icon === 'none') continue
		const cleaned = Array.isArray(record.tokens)
			? record.tokens.filter((token): token is string => typeof token === 'string' && token.trim() !== '')
			: []
		if (cleaned.length > 0) rules.push({ icon, tokens: cleaned })
	}
	return rules
}

/** 候选串命中词元：全等，或词元后紧跟 - / . / 版本数字（deepseek-v3、qwen2.5）。 */
function tokenMatches(candidate: string, token: string): boolean {
	if (candidate === token) return true
	if (!candidate.startsWith(token)) return false
	const next = candidate[token.length]
	if (next !== undefined && /[-.\d]/.test(next)) return true
	// 无分隔的长词元前缀也算（deepseekv3 命中 deepseek），短词元不放行防误配。
	return token.length >= 5
}

/**
 * 模型名 → LLM 图标：显式保存的图标优先，其次规则相似度匹配，最后回落 none。
 * `modelName` 支持 `provider/model` 形态：取最后一段参与比对，避免
 * openrouter/ 前缀把标识符撑到全无匹配；规则按给出顺序，先命中者胜。
 */
export function matchLlmIcon(
	value: unknown,
	modelName = '',
	rules: readonly LlmIconRule[] = DEFAULT_ICON_RULES,
): LlmIconName {
	const saved = parseLlmIconName(value)
	if (saved) return saved
	const raw = modelName.trim()
	if (!raw) return 'none'
	const tail = raw.split('/').pop() ?? raw
	const candidates = [...new Set([raw, tail])].map(normalizeToken).filter(Boolean)
	if (candidates.length === 0) return 'none'
	for (const rule of rules) {
		for (const token of rule.tokens) {
			const normalized = normalizeToken(token)
			if (!normalized) continue
			if (candidates.some((candidate) => tokenMatches(candidate, normalized))) return rule.icon
		}
	}
	return 'none'
}
