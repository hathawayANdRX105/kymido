// 工具种类 → 普通字形名；工具卡片与思考链步骤共用同一图标注册表。
// execute 按产品要求使用 wrench；other 保留同一通用工具字形。
import type { IconName } from '$ui/icon/index.js'
import type { ChatToolKind } from './types.js'

export const TOOL_ICONS: Record<ChatToolKind, IconName> = {
	read: 'file-text',
	search: 'search',
	edit: 'pencil',
	execute: 'wrench',
	completion: 'badge-check',
	other: 'wrench',
}
