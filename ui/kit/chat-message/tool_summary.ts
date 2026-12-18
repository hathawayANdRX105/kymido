// 工具调用的种类/内容与参数解析：摘要行统一为 `种类 · 内容`，完整输入留在展开区。
import type { ChatToolCall } from './types.js'

function parseRecord(raw: string | undefined): Record<string, unknown> | null {
	const text = raw?.trim()
	if (!text?.startsWith('{')) return null
	try {
		const value: unknown = JSON.parse(text)
		return value && typeof value === 'object' ? (value as Record<string, unknown>) : null
	} catch {
		return null
	}
}

/** 工具的关键参数：execute 取 command，read/edit 取 path；没有就返回 null。 */
export function toolDetail(tool: ChatToolCall): string | null {
	for (const raw of [tool.title, tool.input]) {
		const record = parseRecord(raw)
		if (!record) continue
		if (typeof record.command === 'string' && record.command.trim()) return record.command.trim()
		if (typeof record.path === 'string' && record.path.trim()) return record.path.trim()
	}
	return null
}

/** 展开区的输入文本：无参数工具的空对象参数不展示。 */
export function toolInput(tool: ChatToolCall): string | null {
	const raw = tool.input?.trim()
	if (!raw) return null
	const record = parseRecord(raw)
	if (record && Object.keys(record).length === 0) return null
	return raw
}

/** 摘要行左侧的种类：execute 统一为 bash，其余用工具名。 */
export function toolKind(tool: ChatToolCall): string {
	return tool.kind === 'execute' ? 'bash' : tool.name
}

/** 摘要行右侧的内容：优先关键参数，其次工具标题；空对象参数不展示。 */
export function toolContent(tool: ChatToolCall): string {
	const detail = toolDetail(tool)
	if (detail) return detail
	const title = tool.title.trim()
	const name = tool.name.trim()
	if (!title || title === name) return ''
	const preview = title.startsWith(name) ? title.slice(name.length).trim() : title
	const emptyArgs = parseRecord(preview)
	if (emptyArgs && Object.keys(emptyArgs).length === 0) return ''
	return title
}
