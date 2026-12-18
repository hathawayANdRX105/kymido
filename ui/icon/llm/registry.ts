// LLM 图标登记表：模型项必须带 vendor + model，厂商项只作为模型缺失时的回退。
//
// 这张表是图标元数据、检索别名与去重关系的唯一正本。SVG 文件仍按
// models/ 与 brands/ 分组存放；新增图标时必须先补表，再补资产。
import { MODEL_MARKS, type ModelMarkName } from './models/index.js'
import { VENDOR_MARKS, type VendorName } from './brand_marks.js'

export { MODEL_MARKS, VENDOR_MARKS }
export type { ModelMarkName, VendorName }

type ModelIconDefinition = {
	kind: 'model'
	key: ModelMarkName
	vendor: VendorName
	model: string
	label: string
	aliases: readonly string[]
}

type VendorIconDefinition = {
	kind: 'vendor'
	key: VendorName
	vendor: VendorName
	model: null
	label: string
	aliases: readonly string[]
	/** 母品牌与已有模型重复时归一到模型项，不进入选择器。 */
	duplicateOf?: ModelMarkName
	/** 显式保留的非典型 LLM 厂商说明。 */
	note?: string
}

export type LlmIconDefinition = ModelIconDefinition | VendorIconDefinition

/// 模型图标表。`vendor + model` 必须唯一，禁止用厂商 logo 冒充模型图标。
export const MODEL_ICON_TABLE: readonly ModelIconDefinition[] = [
	{
		kind: 'model',
		key: 'baichuan',
		vendor: 'baichuan',
		model: 'baichuan',
		label: 'Baichuan',
		aliases: ['百川'],
	},
	{
		kind: 'model',
		key: 'claude',
		vendor: 'anthropic',
		model: 'claude',
		label: 'Claude',
		aliases: ['anthropic'],
	},
	{
		kind: 'model',
		key: 'command',
		vendor: 'cohere',
		model: 'command',
		label: 'Command',
		aliases: ['cohere', '加拿大'],
	},
	{
		kind: 'model',
		key: 'deepseek',
		vendor: 'deepseek',
		model: 'deepseek',
		label: 'DeepSeek',
		aliases: ['深度求索'],
	},
	{
		kind: 'model',
		key: 'doubao',
		vendor: 'bytedance',
		model: 'doubao',
		label: 'Doubao',
		aliases: ['豆包', '字节跳动', 'bytedance', 'seed'],
	},
	{
		kind: 'model',
		key: 'gemini',
		vendor: 'google',
		model: 'gemini',
		label: 'Gemini',
		aliases: ['google', '谷歌'],
	},
	{
		kind: 'model',
		key: 'gemma',
		vendor: 'google',
		model: 'gemma',
		label: 'Gemma',
		aliases: ['google', '谷歌'],
	},
	{
		kind: 'model',
		key: 'glm',
		vendor: 'zhipu',
		model: 'glm',
		label: 'GLM',
		aliases: ['glm', 'z.ai', 'zai', '智谱', 'zhipu'],
	},
	{
		kind: 'model',
		key: 'gpt',
		vendor: 'openai',
		model: 'gpt',
		label: 'GPT',
		aliases: ['openai', 'chatgpt'],
	},
	{
		kind: 'model',
		key: 'grok',
		vendor: 'xai',
		model: 'grok',
		label: 'Grok',
		aliases: ['xai', '马斯克'],
	},
	{
		kind: 'model',
		key: 'hunyuan',
		vendor: 'tencent',
		model: 'hunyuan',
		label: 'Hunyuan',
		aliases: ['混元', '腾讯', 'tencent'],
	},
	{
		kind: 'model',
		key: 'internlm',
		vendor: 'internlm',
		model: 'internlm',
		label: 'InternLM',
		aliases: ['书生', '上海人工智能实验室'],
	},
	{
		kind: 'model',
		key: 'jamba',
		vendor: 'ai21',
		model: 'jamba',
		label: 'Jamba',
		aliases: ['ai21', '以色列', 'israel'],
	},
	{
		kind: 'model',
		key: 'kimi',
		vendor: 'moonshot',
		model: 'kimi',
		label: 'Kimi',
		aliases: ['月之暗面', 'moonshot'],
	},
	{
		kind: 'model',
		key: 'llama',
		vendor: 'meta',
		model: 'llama',
		label: 'Llama',
		aliases: ['meta', '脸书'],
	},
	{ kind: 'model', key: 'llava', vendor: 'llava', model: 'llava', label: 'LLaVA', aliases: [] },
	{
		kind: 'model',
		key: 'local',
		vendor: 'ollama',
		model: 'local',
		label: 'Local',
		aliases: ['ollama', '本地'],
	},
	{
		kind: 'model',
		key: 'minimax',
		vendor: 'minimax',
		model: 'minimax',
		label: 'MiniMax',
		aliases: ['海螺', 'abab'],
	},
	{
		kind: 'model',
		key: 'mimo',
		vendor: 'xiaomi',
		model: 'mimo',
		label: 'MiMo',
		aliases: ['xiaomi', '小米'],
	},
	{
		kind: 'model',
		key: 'mistral',
		vendor: 'mistral',
		model: 'mistral',
		label: 'Mistral',
		aliases: ['法国', 'france', '欧洲', 'europe'],
	},
	{
		kind: 'model',
		key: 'nova',
		vendor: 'aws',
		model: 'nova',
		label: 'Nova',
		aliases: ['aws', 'amazon', '亚马逊'],
	},
	{
		kind: 'model',
		key: 'palm',
		vendor: 'google',
		model: 'palm',
		label: 'PaLM',
		aliases: ['google', '谷歌'],
	},
	{
		kind: 'model',
		key: 'phi',
		vendor: 'microsoft',
		model: 'phi',
		label: 'Phi',
		aliases: ['microsoft', '微软'],
	},
	{
		kind: 'model',
		key: 'qwen',
		vendor: 'qwen',
		model: 'qwen',
		label: 'Qwen',
		aliases: ['通义千问', '阿里', '阿里巴巴', 'tongyi', 'alibaba'],
	},
	{
		kind: 'model',
		key: 'sensenova',
		vendor: 'sensenova',
		model: 'sensenova',
		label: 'SenseNova',
		aliases: ['商汤'],
	},
	{
		kind: 'model',
		key: 'sonar',
		vendor: 'perplexity',
		model: 'sonar',
		label: 'Sonar',
		aliases: ['perplexity', '搜索'],
	},
	{
		kind: 'model',
		key: 'spark',
		vendor: 'iflytek',
		model: 'spark',
		label: 'Spark',
		aliases: ['iflytek', '讯飞'],
	},
	{
		kind: 'model',
		key: 'step',
		vendor: 'stepfun',
		model: 'step',
		label: 'Step',
		aliases: ['stepfun', '阶跃星辰'],
	},
	{
		kind: 'model',
		key: 'tiangong',
		vendor: 'alibaba',
		model: 'tiangong',
		label: 'Tiangong',
		aliases: ['alibaba', '阿里', '通义千问'],
	},
	{
		kind: 'model',
		key: 'wenxin',
		vendor: 'baidu',
		model: 'wenxin',
		label: 'Wenxin',
		aliases: ['baidu', '百度', '文心', 'ernie'],
	},
	{
		kind: 'model',
		key: 'yi',
		vendor: 'yi',
		model: 'yi',
		label: 'Yi',
		aliases: ['零一万物', '01.ai'],
	},
]

/// 厂商回退表。`duplicateOf` 指向模型项时不再单独展示，避免 OpenAI/GPT 这类重复。
export const VENDOR_ICON_TABLE: readonly VendorIconDefinition[] = [
	{
		kind: 'vendor',
		key: 'ai21',
		vendor: 'ai21',
		model: null,
		label: 'AI21',
		aliases: ['以色列', 'israel'],
		duplicateOf: 'jamba',
	},
	{
		kind: 'vendor',
		key: 'alephalpha',
		vendor: 'alephalpha',
		model: null,
		label: 'Aleph Alpha',
		aliases: ['德国', 'germany', '欧洲', 'europe'],
	},
	{
		kind: 'vendor',
		key: 'alibaba',
		vendor: 'alibaba',
		model: null,
		label: 'Alibaba',
		aliases: ['阿里', '阿里巴巴', 'alibaba'],
		duplicateOf: 'qwen',
	},
	{
		kind: 'vendor',
		key: 'anthropic',
		vendor: 'anthropic',
		model: null,
		label: 'Anthropic',
		aliases: ['claude'],
		duplicateOf: 'claude',
	},
	{
		kind: 'vendor',
		key: 'aws',
		vendor: 'aws',
		model: null,
		label: 'AWS',
		aliases: ['amazon', '亚马逊'],
		duplicateOf: 'nova',
	},
	{
		kind: 'vendor',
		key: 'baichuan',
		vendor: 'baichuan',
		model: null,
		label: 'Baichuan',
		aliases: ['百川'],
		duplicateOf: 'baichuan',
	},
	{
		kind: 'vendor',
		key: 'baidu',
		vendor: 'baidu',
		model: null,
		label: 'Baidu',
		aliases: ['百度', '文心', 'ernie'],
		duplicateOf: 'wenxin',
	},
	{
		kind: 'vendor',
		key: 'bfl',
		vendor: 'bfl',
		model: null,
		label: 'Black Forest Labs',
		aliases: ['flux', '德国', 'germany'],
		note: 'Retained by product decision although Flux is an image model.',
	},
	{
		kind: 'vendor',
		key: 'bytedance',
		vendor: 'bytedance',
		model: null,
		label: 'ByteDance',
		aliases: ['字节跳动', 'seed', '豆包'],
		duplicateOf: 'doubao',
	},
	{
		kind: 'vendor',
		key: 'cerebras',
		vendor: 'cerebras',
		model: null,
		label: 'Cerebras',
		aliases: ['wafer', '晶圆'],
	},
	{
		kind: 'vendor',
		key: 'cohere',
		vendor: 'cohere',
		model: null,
		label: 'Cohere',
		aliases: ['command', '加拿大', 'canada'],
		duplicateOf: 'command',
	},
	{
		kind: 'vendor',
		key: 'deepseek',
		vendor: 'deepseek',
		model: null,
		label: 'DeepSeek',
		aliases: ['深度求索'],
		duplicateOf: 'deepseek',
	},
	{
		kind: 'vendor',
		key: 'gemini',
		vendor: 'gemini',
		model: null,
		label: 'Gemini',
		aliases: ['google', '谷歌'],
		duplicateOf: 'gemini',
	},
	{
		kind: 'vendor',
		key: 'giteeai',
		vendor: 'giteeai',
		model: null,
		label: 'Gitee AI',
		aliases: ['gitee', '码云'],
		note: 'Retained by product decision as a model platform.',
	},
	{
		kind: 'vendor',
		key: 'google',
		vendor: 'google',
		model: null,
		label: 'Google',
		aliases: ['谷歌', 'gemini', 'gemma'],
		duplicateOf: 'gemini',
	},
	{
		kind: 'vendor',
		key: 'huawei',
		vendor: 'huawei',
		model: null,
		label: 'Huawei',
		aliases: ['华为', '盘古', 'pangu'],
	},
	{
		kind: 'vendor',
		key: 'huggingface',
		vendor: 'huggingface',
		model: null,
		label: 'Hugging Face',
		aliases: ['hf', '抱抱脸', '模型库'],
		note: 'Retained by product decision as a model platform.',
	},
	{
		kind: 'vendor',
		key: 'ibm',
		vendor: 'ibm',
		model: null,
		label: 'IBM',
		aliases: ['granite', 'watson'],
	},
	{
		kind: 'vendor',
		key: 'iflytek',
		vendor: 'iflytek',
		model: null,
		label: 'iFlytek',
		aliases: ['讯飞', 'spark'],
		duplicateOf: 'spark',
	},
	{
		kind: 'vendor',
		key: 'internlm',
		vendor: 'internlm',
		model: null,
		label: 'InternLM',
		aliases: ['书生', '上海人工智能实验室'],
		duplicateOf: 'internlm',
	},
	{
		kind: 'vendor',
		key: 'lg',
		vendor: 'lg',
		model: null,
		label: 'LG',
		aliases: ['韩国', 'korea', 'exaone'],
	},
	{
		kind: 'vendor',
		key: 'liquid',
		vendor: 'liquid',
		model: null,
		label: 'Liquid',
		aliases: ['lfm', '液体'],
	},
	{
		kind: 'vendor',
		key: 'llava',
		vendor: 'llava',
		model: null,
		label: 'LLaVA',
		aliases: [],
		duplicateOf: 'llava',
	},
	{
		kind: 'vendor',
		key: 'meta',
		vendor: 'meta',
		model: null,
		label: 'Meta',
		aliases: ['llama', '脸书'],
		duplicateOf: 'llama',
	},
	{
		kind: 'vendor',
		key: 'microsoft',
		vendor: 'microsoft',
		model: null,
		label: 'Microsoft',
		aliases: ['copilot', 'phi', '微软'],
		duplicateOf: 'phi',
	},
	{
		kind: 'vendor',
		key: 'minimax',
		vendor: 'minimax',
		model: null,
		label: 'MiniMax',
		aliases: ['海螺', 'abab'],
		duplicateOf: 'minimax',
	},
	{
		kind: 'vendor',
		key: 'mistral',
		vendor: 'mistral',
		model: null,
		label: 'Mistral',
		aliases: ['法国', 'france', '欧洲', 'europe'],
		duplicateOf: 'mistral',
	},
	{
		kind: 'vendor',
		key: 'moonshot',
		vendor: 'moonshot',
		model: null,
		label: 'Moonshot',
		aliases: ['kimi', '月之暗面'],
		duplicateOf: 'kimi',
	},
	{
		kind: 'vendor',
		key: 'nvidia',
		vendor: 'nvidia',
		model: null,
		label: 'NVIDIA',
		aliases: ['nemotron', '英伟达'],
	},
	{
		kind: 'vendor',
		key: 'ollama',
		vendor: 'ollama',
		model: null,
		label: 'Ollama',
		aliases: ['local', '本地', '运行'],
		duplicateOf: 'local',
	},
	{
		kind: 'vendor',
		key: 'openai',
		vendor: 'openai',
		model: null,
		label: 'OpenAI',
		aliases: ['chatgpt', 'gpt'],
		duplicateOf: 'gpt',
	},
	{
		kind: 'vendor',
		key: 'openrouter',
		vendor: 'openrouter',
		model: null,
		label: 'OpenRouter',
		aliases: ['router', '聚合'],
		note: 'Retained by product decision as a routing platform.',
	},
	{
		kind: 'vendor',
		key: 'perplexity',
		vendor: 'perplexity',
		model: null,
		label: 'Perplexity',
		aliases: ['search', '搜索'],
		duplicateOf: 'sonar',
	},
	{
		kind: 'vendor',
		key: 'poolside',
		vendor: 'poolside',
		model: null,
		label: 'Poolside',
		aliases: ['code', '代码'],
	},
	{
		kind: 'vendor',
		key: 'qwen',
		vendor: 'qwen',
		model: null,
		label: 'Qwen',
		aliases: ['通义千问', '阿里', '阿里巴巴', 'tongyi', 'alibaba'],
		duplicateOf: 'qwen',
	},
	{
		kind: 'vendor',
		key: 'reka',
		vendor: 'reka',
		model: null,
		label: 'Reka',
		aliases: ['核心', '多模态'],
	},
	{
		kind: 'vendor',
		key: 'sakana',
		vendor: 'sakana',
		model: null,
		label: 'Sakana',
		aliases: ['日本', 'japan'],
	},
	{
		kind: 'vendor',
		key: 'sensenova',
		vendor: 'sensenova',
		model: null,
		label: 'SenseNova',
		aliases: ['商汤'],
		duplicateOf: 'sensenova',
	},
	{
		kind: 'vendor',
		key: 'stability',
		vendor: 'stability',
		model: null,
		label: 'Stability AI',
		aliases: ['stable diffusion', 'sdxl', '稳定'],
	},
	{
		kind: 'vendor',
		key: 'stepfun',
		vendor: 'stepfun',
		model: null,
		label: 'StepFun',
		aliases: ['阶跃星辰', 'step'],
		duplicateOf: 'step',
	},
	{
		kind: 'vendor',
		key: 'tencent',
		vendor: 'tencent',
		model: null,
		label: 'Tencent',
		aliases: ['腾讯', '混元', 'hunyuan'],
		duplicateOf: 'hunyuan',
	},
	{
		kind: 'vendor',
		key: 'tii',
		vendor: 'tii',
		model: null,
		label: 'TII',
		aliases: ['falcon', '阿联酋', 'uae'],
	},
	{
		kind: 'vendor',
		key: 'upstage',
		vendor: 'upstage',
		model: null,
		label: 'Upstage',
		aliases: ['韩国', 'korea', 'solar'],
	},
	{
		kind: 'vendor',
		key: 'xai',
		vendor: 'xai',
		model: null,
		label: 'xAI',
		aliases: ['grok', '马斯克'],
		duplicateOf: 'grok',
	},
	{
		kind: 'vendor',
		key: 'xiaomi',
		vendor: 'xiaomi',
		model: null,
		label: 'Xiaomi',
		aliases: ['小米', 'mimo'],
		duplicateOf: 'mimo',
	},
	{
		kind: 'vendor',
		key: 'yandex',
		vendor: 'yandex',
		model: null,
		label: 'Yandex',
		aliases: ['俄罗斯', 'russia', 'yandexgpt'],
	},
	{
		kind: 'vendor',
		key: 'yi',
		vendor: 'yi',
		model: null,
		label: 'Yi',
		aliases: ['零一万物', '01.ai'],
		duplicateOf: 'yi',
	},
	{
		kind: 'vendor',
		key: 'zhipu',
		vendor: 'zhipu',
		model: null,
		label: 'Zhipu',
		aliases: ['智谱', 'glm', 'z.ai'],
		duplicateOf: 'glm',
	},
]

/// 完整登记表：模型项在前，厂商回退项在后；重复厂商项不进入选择器。
export const LLM_ICON_TABLE: readonly LlmIconDefinition[] = [
	...MODEL_ICON_TABLE,
	...VENDOR_ICON_TABLE.filter(
		(entry) => entry.duplicateOf === undefined && !Object.hasOwn(MODEL_MARKS, entry.key),
	),
]

export const LLM_ICON_DEFINITIONS = LLM_ICON_TABLE

const VENDOR_CANONICAL_MODEL = Object.fromEntries(
	VENDOR_ICON_TABLE.filter((entry) => entry.duplicateOf !== undefined).map((entry) => [
		entry.key,
		entry.duplicateOf,
	]),
) as Partial<Record<VendorName, ModelMarkName>>

const ALIAS_KEYS: Record<string, LlmIconDefinition['key']> = {}
for (const entry of LLM_ICON_TABLE) {
	for (const alias of [entry.key, ...entry.aliases]) {
		ALIAS_KEYS[alias.toLowerCase()] = entry.key
	}
}

export type LlmIconName = ModelMarkName | VendorName | 'none'

/** 厂商回退优先归一到重复资产对应的模型项。 */
export function vendorFallback(vendor: VendorName): LlmIconName {
	return VENDOR_CANONICAL_MODEL[vendor] ?? vendor
}

/** 持久化值、型号与厂商别名统一解析为选择器中的规范键。 */
export function parseLlmIconName(value: unknown): LlmIconName | null {
	if (typeof value !== 'string') return null
	const name = value.trim().toLowerCase()
	if (name === 'none') return 'none'
	if (Object.hasOwn(MODEL_MARKS, name)) return name as ModelMarkName
	if (Object.hasOwn(VENDOR_MARKS, name)) return vendorFallback(name as VendorName)
	return ALIAS_KEYS[name] ?? null
}

/** 取模型或厂商登记项，供展示标签与测试使用。 */
export function llmIconDefinition(key: LlmIconName): LlmIconDefinition | null {
	return LLM_ICON_TABLE.find((entry) => entry.key === key) ?? null
}
