// 厂商标志资产：模型图标缺失时的回退 SVG。
// 元数据、别名与重复资产归一规则统一见 ./registry.ts。
//
// 每张 SVG 用 ?raw 静态导入，编译期内联；名称集合同时成为类型与运行时表。
import ai21 from './brands/ai21.svg?raw'
import alephalpha from './brands/alephalpha.svg?raw'
import alibaba from './brands/alibaba.svg?raw'
import anthropic from './brands/anthropic.svg?raw'
import aws from './brands/aws.svg?raw'
import baichuan from './brands/baichuan.svg?raw'
import baidu from './brands/baidu.svg?raw'
import bfl from './brands/bfl.svg?raw'
import bytedance from './brands/bytedance.svg?raw'
import cerebras from './brands/cerebras.svg?raw'
import cohere from './brands/cohere.svg?raw'
import deepseek from './brands/deepseek.svg?raw'
import gemini from './brands/gemini.svg?raw'
import giteeai from './brands/giteeai.svg?raw'
import google from './brands/google.svg?raw'
import huawei from './brands/huawei.svg?raw'
import huggingface from './brands/huggingface.svg?raw'
import ibm from './brands/ibm.svg?raw'
import iflytek from './brands/iflytek.svg?raw'
import internlm from './brands/internlm.svg?raw'
import lg from './brands/lg.svg?raw'
import liquid from './brands/liquid.svg?raw'
import llava from './brands/llava.svg?raw'
import meta from './brands/meta.svg?raw'
import microsoft from './brands/microsoft.svg?raw'
import minimax from './brands/minimax.svg?raw'
import mistral from './brands/mistral.svg?raw'
import moonshot from './brands/moonshot.svg?raw'
import nvidia from './brands/nvidia.svg?raw'
import ollama from './brands/ollama.svg?raw'
import openai from './brands/openai.svg?raw'
import openrouter from './brands/openrouter.svg?raw'
import perplexity from './brands/perplexity.svg?raw'
import poolside from './brands/poolside.svg?raw'
import qwen from './brands/qwen.svg?raw'
import reka from './brands/reka.svg?raw'
import sakana from './brands/sakana.svg?raw'
import sensenova from './brands/sensenova.svg?raw'
import stability from './brands/stability.svg?raw'
import stepfun from './brands/stepfun.svg?raw'
import tencent from './brands/tencent.svg?raw'
import tii from './brands/tii.svg?raw'
import upstage from './brands/upstage.svg?raw'
import xai from './brands/xai.svg?raw'
import xiaomi from './brands/xiaomi.svg?raw'
import yandex from './brands/yandex.svg?raw'
import yi from './brands/yi.svg?raw'
import zhipu from './brands/zhipu.svg?raw'

/// 厂商名称 -> 标志原文；键就是持久化 llm_icon 的合法回退值。
export const VENDOR_MARKS = {
	ai21,
	alephalpha,
	alibaba,
	anthropic,
	aws,
	baichuan,
	baidu,
	bfl,
	bytedance,
	cerebras,
	cohere,
	deepseek,
	gemini,
	giteeai,
	google,
	huawei,
	huggingface,
	ibm,
	iflytek,
	internlm,
	lg,
	liquid,
	llava,
	meta,
	microsoft,
	minimax,
	mistral,
	moonshot,
	nvidia,
	ollama,
	openai,
	openrouter,
	perplexity,
	poolside,
	qwen,
	reka,
	sakana,
	sensenova,
	stability,
	stepfun,
	tencent,
	tii,
	upstage,
	xai,
	xiaomi,
	yandex,
	yi,
	zhipu,
} as const

export type VendorName = keyof typeof VENDOR_MARKS

/** 名称是否属于已知厂商标志。 */
export function isVendorMark(name: string): name is VendorName {
	return Object.hasOwn(VENDOR_MARKS, name)
}

const MONOCHROME_FILLS = [
	'none',
	'currentcolor',
	'#000',
	'#000000',
	'black',
	'#fff',
	'#ffffff',
	'white',
]

/** 把渐变引用展开成停止色，判断整张 SVG 是否只能使用前景色。 */
function resolveFills(value: string, mark: string): string[] {
	const reference = value.match(/^url\(#([^)]+)\)$/)
	if (!reference) return [value]
	const id = reference[1]!
	const paint = mark.match(
		new RegExp(`id="${id}"[\\s\\S]*?</(?:linearGradient|radialGradient|pattern)>`),
	)
	if (!paint) return [value]
	const stops = [...paint[0].matchAll(/(?:stop-color|fill)="([^"]+)"/g)].map((entry) => entry[1]!)
	return stops.length > 0 ? stops : [value]
}

/** 单色标记统一随前景色；彩色标记保留自身颜色。 */
export function isMonoMark(mark: string): boolean {
	const fills = [...mark.matchAll(/fill="([^"]+)"/g)].flatMap((entry) =>
		resolveFills(entry[1]!, mark),
	)
	return fills.every((value) => MONOCHROME_FILLS.includes(value.toLowerCase()))
}
