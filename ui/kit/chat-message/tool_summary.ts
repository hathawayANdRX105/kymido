// 工具调用的种类/内容与参数解析：摘要行统一为 `种类 · 内容`，完整输入留在展开区。
import { parseToolArgs } from './chain_work.js'
import { isSpecialTool } from './tool_icons.js'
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
	return detailFromRows(tool.input)
}

/** 历史预览已是 `key: value` 逐行文本（后端整理过，不再是 JSON）：从行里取 command/path。 */
function detailFromRows(raw: string | undefined): string | null {
	if (!raw) return null
	for (const line of raw.split('\n')) {
		const match = /^(command|path):\s*(.*)$/.exec(line)
		if (match && match[2].trim()) return match[2].trim()
	}
	return null
}

/** 展开区的输入文本：对象参数按条目一行一条（`key: value`），非对象原样；无参数工具的空对象参数不展示。 */
export function toolInputText(tool: ChatToolCall): string | null {
	// 完成调用（goal action=done）是终止回执，参数不展示（同 complete_task 的旧行为）。
	if (tool.kind === 'completion') return null
	const raw = tool.input?.trim()
	if (!raw) return null
	const record = parseRecord(raw)
	if (!record) return raw
	const entries = Object.entries(record)
	if (entries.length === 0) return null
	return entries
		.map(([key, value]) => `${key}: ${typeof value === 'string' ? value : JSON.stringify(value)}`)
		.join('\n')
}

/** 摘要行左侧的种类：execute 统一为 shell；完成调用显示 goal done；其余用工具名。 */
export function toolKind(tool: ChatToolCall): string {
	if (tool.kind === 'completion') return 'goal done'
	return tool.kind === 'execute' ? 'shell' : tool.name
}

/** 按行拆分（末尾换行不算新的一行，与后端 splitlines 同口径）。 */
export function splitLines(text: string): string[] {
	if (!text) return []
	const lines = text.split('\n')
	if (lines[lines.length - 1] === '') lines.pop()
	return lines
}

/** 取前 limit 行（不足则全文）；用于折叠态的预览显示。 */
export function previewLines(text: string, limit: number): string {
	return splitLines(text).slice(0, limit).join('\n')
}

/** 特殊工具的摘要正文：按 action 参数拼一行；名单见 tool_icons.SPECIAL_TOOL_NAMES。 */
function specialToolContent(tool: ChatToolCall): string | null {
	if (!isSpecialTool(tool.name)) return null
	if (tool.kind === 'completion') return ''
	const args = parseToolArgs(tool.input)
	if (!args) return null
	const action = typeof args.action === 'string' && args.action ? args.action : ''
	if (!action) return null
	const parts: string[] = [action]
	if (typeof args.title === 'string' && args.title.trim()) parts.push(args.title.trim())
	else if (typeof args.brief === 'string' && args.brief.trim()) parts.push(args.brief.trim())
	else if (typeof args.tool === 'string' && args.tool.trim()) parts.push(args.tool.trim())
	else if (typeof args.section === 'string' && args.section.trim()) parts.push(args.section.trim())
	else if (typeof args.pattern === 'string' && args.pattern.trim()) parts.push(args.pattern.trim())
	else if (typeof args.seq === 'number') parts.push(`seq ${args.seq}`)
	else if (typeof args.count === 'number') parts.push(`+${args.count}`)
	// 内容只拼一次（action + 参数用空格连）；种类与内容之间的点由摘要行的 label/detail 分隔符负责，
	// 这里再插一个点就会出现两个点。
	return parts.join(' ')
}

/** 摘要行右侧的内容：优先关键参数，其次工具标题；空对象参数不展示。 */
export function toolContent(tool: ChatToolCall): string {
	// 完成调用（goal action=done）是终止回执：摘要行只留种类，不显示参数内容。
	if (tool.kind === 'completion') return ''
	const special = specialToolContent(tool)
	if (special !== null) return special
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
