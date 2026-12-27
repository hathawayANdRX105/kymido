import { describe, expect, it } from 'vitest'
import samples from './parity_samples.json'
import type { ChatToolCall } from './types.js'
import { previewLines, splitLines, toolContent, toolDetail, toolInputText, toolKind } from './tool_summary.js'

function makeTool(over: Partial<ChatToolCall> = {}): ChatToolCall {
	return {
		id: 't1',
		name: 'bash',
		kind: 'execute',
		title: 'bash',
		status: 'completed',
		...over,
	}
}

describe('工具摘要', () => {
	it('execute 统一显示为 shell，完成调用显示 goal done，其余用工具名', () => {
		expect(toolKind(makeTool())).toBe('shell')
		expect(toolKind(makeTool({ name: 'goal', kind: 'completion', input: '{"action":"done"}' }))).toBe('goal done')
		expect(toolKind(makeTool({ name: 'read', kind: 'read' }))).toBe('read')
	})

	it('摘要内容优先关键参数，空对象参数不展示', () => {
		expect(toolContent(makeTool({ input: '{"command":"ls -la"}' }))).toBe('ls -la')
		expect(toolDetail(makeTool({ input: '{"path":" src/a.ts "}' }))).toBe('src/a.ts')
		expect(toolContent(makeTool({ name: 'goal', kind: 'completion', title: 'goal {"action":"done"}' }))).toBe('')
	})
})

describe('展开区输入文本', () => {
	it('对象参数按条目一行一条：key: value', () => {
		// 与后端 views._tool_input_text 共享的样例表（tests/g3_router/test_g3_router_events_views.py 同表）。
		expect(toolInputText(makeTool({ input: '{"command":"ls -la"}' }))).toBe('command: ls -la')
		expect(
			toolInputText(
				makeTool({ name: 'read', kind: 'read', input: '{"path":"README.md","start_line":1,"line_count":20}' }),
			),
		).toBe('path: README.md\nstart_line: 1\nline_count: 20')
		expect(toolInputText(makeTool({ input: '{"command":"ls","case_insensitive":true}' }))).toBe(
			'command: ls\ncase_insensitive: true',
		)
		expect(
			toolInputText(makeTool({ input: '{"command":"echo hi","content":"row 0\\nrow 1"}' })),
		).toBe('command: echo hi\ncontent: row 0\nrow 1')
		expect(toolInputText(makeTool({ input: 'raw not json' }))).toBe('raw not json')
	})

	it('非字符串参数原样展开，空对象不展示，非对象输入原样保留', () => {
		expect(toolInputText(makeTool({ input: '{"command":"ls","case_insensitive":true}' }))).toBe(
			'command: ls\ncase_insensitive: true',
		)
		expect(toolInputText(makeTool({ name: 'goal', kind: 'completion', input: '{"action":"done"}' }))).toBeNull()
		expect(toolInputText(makeTool({ input: 'raw not json' }))).toBe('raw not json')
		expect(toolInputText(makeTool({ input: undefined }))).toBeNull()
	})

	it('历史预览已是 key: value 行文本：摘要从行里取关键参数', () => {
		const tool = makeTool({ input: 'command: ls -la\ntimeout: 30' })
		expect(toolDetail(tool)).toBe('ls -la')
		expect(toolContent(tool)).toBe('ls -la')
	})
})

// 与后端 views._tool_input_text 共用同一张样例表（tests/g3_router 同文件断言）。
const TOOL_INPUT_SAMPLES = samples.tool_input_samples.map(
	({ arguments: args, text }) => [args, text] as const,
)

describe('工具输入格式化（与后端同口径）', () => {
	it.each(TOOL_INPUT_SAMPLES)('「%s」', (args, expected) => {
		expect(toolInputText(makeTool({ input: args })) ?? '').toBe(expected)
	})
})

describe('行截取', () => {
	it('按行拆分时末尾换行不算新的一行', () => {
		expect(splitLines('a\nb\n')).toEqual(['a', 'b'])
		expect(splitLines('a\nb')).toEqual(['a', 'b'])
		expect(splitLines('')).toEqual([])
	})

	it('取前 limit 行预览，不足则全文', () => {
		const text = ['1', '2', '3', '4', '5'].join('\n')
		expect(previewLines(text, 3)).toBe('1\n2\n3')
		expect(previewLines(text, 7)).toBe(text)
		expect(previewLines('a\nb\n', 2)).toBe('a\nb')
	})
})
