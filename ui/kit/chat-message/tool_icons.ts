// 工具种类 → 普通字形名；工具卡片与思考链步骤共用同一图标注册表。
// goal / keyframe / help-square-rounded / bright-star / report-search 是任务状态与工具面工具，各有独立字形：
// 折叠时用 outline（pulsoicon solid=false），展开时 ChainOfThoughtStep 传 solid。
// keyframe 有设计好的 solid；其余按选定的字形实现。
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

/** 任务状态工具（goal 工具的各 action）的图标：focus_extend 用 keyframe，其余用 goal。 */
export function goalActionIcon(tool: ChatToolCall): IconName {
	const command = goalCommandOf(tool)
	return command?.action === 'focus_extend' ? 'keyframe' : 'goal'
}

/** 工具调用实际使用的字形：先按工具名匹配独特图标，其余回退到 kind 分类。 */
export function toolIconOf(tool: ChatToolCall): IconName {
	switch (tool.name) {
		case 'goal':
			return goalActionIcon(tool)
		case 'help':
			return 'help-square-rounded'
		case 'context':
			return 'bright-star'
		case 'session_history':
			return 'report-search'
		default:
			return TOOL_ICONS[tool.kind] ?? 'wrench'
	}
}
