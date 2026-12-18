// 模型标记资产：具体模型（GPT、Claude、Gemini……）的静态 SVG 原文。
// 元数据、vendor/model 关系与去重规则统一见 ../registry.ts。
//
// 每个文件显式导入而不是运行时扫描目录：名称集合同时成为类型与运行时表，
// 增删标记时类型检查会指出未同步的调用方。SVG 在编译期内联，不产生请求。
import baichuan from './baichuan.svg?raw'
import claude from './claude.svg?raw'
import command from './command.svg?raw'
import deepseek from './deepseek.svg?raw'
import doubao from './doubao.svg?raw'
import gemini from './gemini.svg?raw'
import gemma from './gemma.svg?raw'
import glm from './glm.svg?raw'
import gpt from './gpt.svg?raw'
import grok from './grok.svg?raw'
import hunyuan from './hunyuan.svg?raw'
import internlm from './internlm.svg?raw'
import jamba from './jamba.svg?raw'
import kimi from './kimi.svg?raw'
import llama from './llama.svg?raw'
import llava from './llava.svg?raw'
import local from './local.svg?raw'
import minimax from './minimax.svg?raw'
import mimo from './mimo.svg?raw'
import mistral from './mistral.svg?raw'
import nova from './nova.svg?raw'
import palm from './palm.svg?raw'
import phi from './phi.svg?raw'
import qwen from './qwen.svg?raw'
import sensenova from './sensenova.svg?raw'
import sonar from './sonar.svg?raw'
import spark from './spark.svg?raw'
import step from './step.svg?raw'
import tiangong from './tiangong.svg?raw'
import wenxin from './wenxin.svg?raw'
import yi from './yi.svg?raw'

/// 模型名称 -> 标记原文；键就是持久化 llm_icon 的合法取值。
export const MODEL_MARKS = {
	baichuan,
	claude,
	command,
	deepseek,
	doubao,
	gemini,
	gemma,
	glm,
	gpt,
	grok,
	hunyuan,
	internlm,
	jamba,
	kimi,
	llama,
	llava,
	local,
	minimax,
	mimo,
	mistral,
	nova,
	palm,
	phi,
	qwen,
	sensenova,
	sonar,
	spark,
	step,
	tiangong,
	wenxin,
	yi,
} as const

export type ModelMarkName = keyof typeof MODEL_MARKS

/** 名称是否属于已知模型标记（持久化值校验与类型收窄共用）。 */
export function isModelMark(name: string): name is ModelMarkName {
	return Object.hasOwn(MODEL_MARKS, name)
}
