// 工具种类 → 普通字形名；工具卡片与思考链步骤共用同一图标注册表。
// 特殊工具（下方 SPECIAL_TOOLS）有专属字形，展开时由步骤行决定是否换实心版
// （无设计实心版的字形保持描边）。
import type { IconName } from '$ui/icon/index.js'
import { goalCommandOf } from './chain_work.js'
import type { ChatToolCall, ChatToolKind } from './types.js'

export const TOOL_ICONS: Record<ChatToolKind, IconName> = {
	read: 'file-text',
	search: 'search',
	edit: 'pencil',
	execute: 'wrench',
	completion: 'badge-check',
	other: 'wrench',
}

// ── 特殊工具注册表：图标与摘要规则的唯一名单 ──────────────────────────
// 有专属字形、摘要行按 action 拼装的内置工具（goal / help / context / session_history）。
// 新增特殊工具：登记在这里 + 补图标，其余环节（条目分发、摘要正文）自动跟随。
const FIXED_TOOL_ICONS = {
	help: 'help-square-rounded',
	context: 'bright-star',
	session_history: 'report-search',
} as const satisfies Partial<Record<string, IconName>>

/** 特殊工具名单（goal 不在固定字形表里：它的字形随 action 变）。 */
export const SPECIAL_TOOL_NAMES = ['goal', ...Object.keys(FIXED_TOOL_ICONS)] as const
export type SpecialToolName = (typeof SPECIAL_TOOL_NAMES)[number]

/** 是否特殊工具：决定摘要行的内容是否为 `action 参数`。 */
export function isSpecialTool(name: string): boolean {
	return name === 'goal' || name in FIXED_TOOL_ICONS
}

/** 任务状态工具（goal 工具的各 action）的图标：focus_extend 用 keyframe-plus-in，其余用 goal。 */
export function goalActionIcon(tool: ChatToolCall): IconName {
	const command = goalCommandOf(tool)
	return command?.action === 'focus_extend' ? 'keyframe-plus-in' : 'goal'
}

/** 工具调用实际使用的字形：先按工具名匹配特殊字形，其余回退到 kind 分类。 */
export function toolIconOf(tool: ChatToolCall): IconName {
	if (tool.name === 'goal') return goalActionIcon(tool)
	const fixed = FIXED_TOOL_ICONS[tool.name as keyof typeof FIXED_TOOL_ICONS]
	return fixed ?? (TOOL_ICONS[tool.kind] ?? 'wrench')
}
