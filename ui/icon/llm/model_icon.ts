// 模型展示图标：已保存图标优先，其次匹配模型标记，最后按 owner 回退厂商标志。
import { parseLlmIconName, type LlmIconName } from '../catalog.js'
import { isVendorMark, type VendorName } from './brand_marks.js'
import { vendorFallback } from './registry.js'
import { MODEL_MARKS, type ModelMarkName } from './models/index.js'

const MODEL_MARK_KEYS = (Object.keys(MODEL_MARKS) as ModelMarkName[]).sort(
	(a, b) => b.length - a.length,
)

const OWNER_VENDOR_ALIASES: Record<string, VendorName> = {
	anthropic: 'anthropic',
	claude: 'anthropic',
	openai: 'openai',
	chatgpt: 'openai',
	google: 'gemini',
	googledeepmind: 'gemini',
	gemini: 'gemini',
	deepseek: 'deepseek',
	meta: 'meta',
	facebook: 'meta',
	llama: 'meta',
	xai: 'xai',
	grok: 'xai',
	microsoft: 'microsoft',
	amazon: 'aws',
	aws: 'aws',
	nvidia: 'nvidia',
	cohere: 'cohere',
	bytedance: 'bytedance',
	doubao: 'bytedance',
	baidu: 'baidu',
	wenxin: 'baidu',
	zhipu: 'zhipu',
	gitee: 'giteeai',
	giteeai: 'giteeai',
	mistral: 'mistral',
	moonshot: 'moonshot',
	kimi: 'moonshot',
	minimax: 'minimax',
	tencent: 'tencent',
	hunyuan: 'tencent',
	alibaba: 'qwen',
	qwen: 'qwen',
}

const OWNER_VENDOR_LABELS: Record<string, VendorName> = {
	百度: 'baidu',
	百度文心: 'baidu',
	文心: 'baidu',
	智谱: 'zhipu',
	智谱AI: 'zhipu',
	码云: 'giteeai',
	字节跳动: 'bytedance',
	豆包: 'bytedance',
	腾讯: 'tencent',
	混元: 'tencent',
	阿里: 'qwen',
	通义: 'qwen',
}

/**
 * 模型名里的词元命中模型族：`claude-sonnet-4-5` -> claude，
 * `qwen2.5-coder` -> qwen（族名后的数字视为版本），`mystery` 不会命中 yi。
 */
export function modelIcon(value: unknown, modelName = '', owner = ''): LlmIconName {
	const saved = parseLlmIconName(value)
	if (saved) return saved
	const tokens = modelName.toLowerCase().split(/[^a-z0-9]+/)
	const model = MODEL_MARK_KEYS.find((name) =>
		tokens.some(
			(token) => token === name || (token.startsWith(name) && /^\d/.test(token.slice(name.length))),
		),
	)
	if (model) return model

	const label = owner.trim()
	const labelled = OWNER_VENDOR_LABELS[label]
	if (labelled) return vendorFallback(labelled)
	const key = label.toLowerCase().replaceAll(/[^a-z0-9]/g, '')
	if (Object.hasOwn(OWNER_VENDOR_ALIASES, key)) return vendorFallback(OWNER_VENDOR_ALIASES[key]!)
	return isVendorMark(key) ? vendorFallback(key) : 'none'
}
