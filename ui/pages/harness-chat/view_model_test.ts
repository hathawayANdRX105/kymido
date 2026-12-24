import { describe, expect, it } from 'vitest'
import type { HarnessHistoryMessage, HarnessSessionSummary, ThinkingLevel } from '$api'
import {
	DEFAULT_THINKING,
	applyStreamEvent,
	createAssistantMessage,
	createUserMessage,
	effectiveThinking,
	effortsForModel,
	effortsFromConfig,
	estimateUsage,
	finishMessage,
	formatSessionAge,
	messagesFromHistory,
	modelConfigFields,
	selectableThinkingLevels,
	sessionRowStatus,
	sortEfforts,
	splitSessionsByDirectory,
} from './view_model.js'

describe('聊天流有序 parts', () => {
	it('按事件顺序连续呈现思考、工具和 Markdown 正文', () => {
		let message = createAssistantMessage()
		message = applyStreamEvent(message, { type: 'reasoning', text: '先检查入口。', attempt_id: 1 })
		message = applyStreamEvent(message, { type: 'text', text: '发现待确认项。', attempt_id: 1 })
		message = applyStreamEvent(message, {
			type: 'tool_start',
			id: 'call-1',
			name: 'read',
			kind: 'read',
			title: 'README.md',
		})
		message = applyStreamEvent(message, {
			type: 'reasoning',
			text: '读取后给出结论。',
			attempt_id: 2,
		})
		message = applyStreamEvent(message, {
			type: 'tool_end',
			id: 'call-1',
			status: 'completed',
			output: '文档读取完成',
		})
		message = applyStreamEvent(message, { type: 'text', text: '\n\n**已完成**', attempt_id: 2 })

		expect(message.parts.map((part) => part.type)).toEqual([
			'reasoning',
			'text',
			'tool',
			'reasoning',
			'text',
		])
		expect(message.parts[2]).toMatchObject({
			type: 'tool',
			tool: { id: 'call-1', status: 'completed', output: '文档读取完成' },
		})
		expect(message.text).toBe('发现待确认项。\n\n**已完成**')
	})

	it('相邻同类文本合并分片但不跨过其他事件', () => {
		let message = createAssistantMessage()
		message = applyStreamEvent(message, { type: 'text', text: '先行结论', attempt_id: 1 })
		message = applyStreamEvent(message, {
			type: 'tool_start',
			id: 'call-2',
			name: 'read',
			kind: 'read',
			title: '入口',
		})
		message = applyStreamEvent(message, { type: 'text', text: ' 最终结论', attempt_id: 2 })

		expect(message.parts.map((part) => part.type)).toEqual(['text', 'tool', 'text'])
		expect(message.parts[0]).toMatchObject({ type: 'text', text: '先行结论' })
		expect(message.parts[2]).toMatchObject({ type: 'text', text: ' 最终结论' })
	})

	it('历史序列按 seq 恢复工具前后的推理与 Markdown', () => {
		const history: HarnessHistoryMessage[] = [
			{ seq: 1, kind: 'input', text: '检查入口' },
			{ seq: 2, kind: 'reasoning', text: '先判断读取目标。' },
			{ seq: 3, kind: 'assistant', text: '我先查 README。' },
			{
				seq: 4,
				kind: 'tool_call',
				text: '',
				toolCallId: 'call-3',
				toolName: 'read',
				toolKind: 'read',
			},
			{
				seq: 5,
				kind: 'tool_result',
				text: '',
				toolCallId: 'call-3',
				toolOutput: '读取完成',
				toolFailed: false,
			},
			{ seq: 6, kind: 'reasoning', text: '现在归纳。' },
			{ seq: 7, kind: 'assistant', text: '**完成**' },
		]

		const messages = messagesFromHistory(history)
		expect(messages).toHaveLength(2)
		expect(messages[1]?.parts.map((part) => part.type)).toEqual([
			'reasoning',
			'text',
			'tool',
			'reasoning',
			'text',
		])
		expect(messages[1]?.parts[2]).toMatchObject({
			type: 'tool',
			tool: { status: 'completed', output: '读取完成' },
		})
		expect(messages[1]?.text).toBe('我先查 README。**完成**')
	})

	it('历史工具预览带总行数：inputLines / outputLines 传到工具片段', () => {
		const history: HarnessHistoryMessage[] = [
			{ seq: 1, kind: 'input', text: '跑一下' },
			{
				seq: 2,
				kind: 'tool_call',
				text: '',
				toolCallId: 'call-9',
				toolName: 'bash',
				toolKind: 'execute',
				toolTitle: 'bash {"command":"ls"}',
				toolInput: 'command: ls -la\ntimeout: 30',
				toolInputLines: 12,
			},
			{
				seq: 3,
				kind: 'tool_result',
				text: '',
				toolCallId: 'call-9',
				toolOutput: 'a\nb',
				toolOutputLines: 30,
				toolFailed: false,
			},
		]

		const messages = messagesFromHistory(history)
		expect(messages[1]?.parts[0]).toMatchObject({
			type: 'tool',
			tool: {
				input: 'command: ls -la\ntimeout: 30',
				inputLines: 12,
				output: 'a\nb',
				outputLines: 30,
				seq: 2,
			},
		})
	})

	it('历史文本预览：preview / seq / 全文 token 与字符数传到片段', () => {
		const history: HarnessHistoryMessage[] = [
			{ seq: 1, kind: 'input', text: '解释一下' },
			{
				seq: 2,
				kind: 'reasoning',
				text: '先看目录',
				preview: true,
				textChars: 800,
				textLines: 12,
				textTokens: 420,
			},
			// assistant 正文不做预览截断：无 final 的消息靠它展示与复制。
			{ seq: 3, kind: 'assistant', text: '第一行说明\n' + '完整过程正文'.repeat(40) },
			{ seq: 4, kind: 'final', text: '完成。' },
		]

		const messages = messagesFromHistory(history)
		expect(messages[1]?.parts[0]).toMatchObject({
			type: 'reasoning',
			text: '先看目录',
			preview: true,
			seq: 2,
			chars: 800,
			tokens: 420,
		})
		const assistant = messages[1]?.parts[1]
		expect(assistant).toMatchObject({ type: 'text', seq: 3 })
		if (assistant?.type !== 'text') throw new Error('expected text part')
		expect(assistant.preview).toBeUndefined()
		expect(assistant.chars).toBeUndefined()
		expect(messages[1]?.text).toBe('第一行说明\n' + '完整过程正文'.repeat(40) + '完成。')
	})

	it('无 final 的历史消息：message.text 是完整 assistant 正文（复制不截断）', () => {
		const full = '第一行说明\n' + '完整过程正文'.repeat(60)
		const history: HarnessHistoryMessage[] = [
			{ seq: 1, kind: 'input', text: '继续' },
			{ seq: 2, kind: 'assistant', text: full },
			{ seq: 3, kind: 'turn_end', text: '', stopReason: 'final_missing' },
		]

		const messages = messagesFromHistory(history)
		const message = messages[1]
		expect(message?.status).toBe('final_missing')
		expect(message?.parts.some((part) => part.type === 'final')).toBe(false)
		expect(message?.text).toBe(full)
	})

	it('上下文估算用后端给的全文长度（预览不把估算拉低）', () => {
		const history: HarnessHistoryMessage[] = [
			{ seq: 1, kind: 'input', text: '你好' },
			{
				seq: 2,
				kind: 'reasoning',
				text: '首行',
				preview: true,
				textChars: 400,
				textLines: 10,
			},
			{
				seq: 3,
				kind: 'tool_call',
				text: '',
				toolCallId: 'c1',
				toolName: 'bash',
				toolKind: 'execute',
				toolInput: 'command: ls',
				toolInputLines: 1,
				toolInputChars: 400,
			},
			{ seq: 4, kind: 'tool_result', text: '', toolCallId: 'c1', toolOutput: 'ok', toolOutputLines: 1, toolOutputChars: 400 },
		]

		const usage = estimateUsage(messagesFromHistory(history))
		expect(usage.reasoningTokens).toBe(100)
		expect(usage.outputTokens).toBe(200)
	})

	it('回合停止时收尾在途工具', () => {
		let message = createAssistantMessage()
		message = applyStreamEvent(message, {
			type: 'tool_start',
			id: 'call-4',
			name: 'bash',
			kind: 'execute',
			title: 'sleep',
		})
		const stopped = finishMessage(message, 'stopped')
		expect(stopped.status).toBe('stopped')
		expect(stopped.parts[0]).toMatchObject({ type: 'tool', tool: { status: 'failed' } })
	})

	it('失败尝试只移除自身增量，保留前序内容和已执行工具', () => {
		let message = createAssistantMessage()
		message = applyStreamEvent(message, { type: 'response_start', attempt_id: 1 })
		message = applyStreamEvent(message, { type: 'text', text: '保留的计划。', attempt_id: 1 })
		message = applyStreamEvent(message, { type: 'response_start', attempt_id: 2 })
		message = applyStreamEvent(message, {
			type: 'tool_start',
			id: 'bash-1',
			name: 'bash',
			kind: 'execute',
			title: 'printf OK',
		})
		message = applyStreamEvent(message, {
			type: 'tool_end',
			id: 'bash-1',
			status: 'completed',
			output: 'OK',
		})
		message = applyStreamEvent(message, { type: 'response_start', attempt_id: 3 })
		message = applyStreamEvent(message, { type: 'reasoning', text: '临时推理', attempt_id: 3 })
		message = applyStreamEvent(message, { type: 'text', text: '临时正文', attempt_id: 3 })
		message = applyStreamEvent(message, { type: 'response_reset', attempt_id: 3 })

		expect(message.text).toBe('保留的计划。')
		expect(message.parts.map((part) => part.type)).toEqual(['text', 'tool'])
		expect(message.parts[1]).toMatchObject({
			type: 'tool',
			tool: { status: 'completed', output: 'OK' },
		})
	})

	it('占位 final 与重复历史回答只保留一份正文', () => {
		const [, assistant] = messagesFromHistory([
			{ seq: 1, kind: 'input', text: '解释仓库' },
			{ seq: 2, kind: 'assistant', text: '仓库说明。' },
			{ seq: 3, kind: 'assistant', text: '仓库说明。' },
			{ seq: 4, kind: 'final', text: '...' },
			{ seq: 5, kind: 'turn_end', text: '', stopReason: 'end_turn' },
		])
		expect(assistant?.parts).toEqual([
			expect.objectContaining({ type: 'text', text: '仓库说明。' }),
		])
		expect(assistant?.text).toBe('仓库说明。')
	})

	it('同 attempt 的 text 与 final 双发时只保留 final', () => {
		let message = createAssistantMessage()
		message = applyStreamEvent(message, { type: 'response_start', attempt_id: 1 })
		message = applyStreamEvent(message, { type: 'text', text: '草稿', attempt_id: 1 })
		message = applyStreamEvent(message, { type: 'final', text: '正式报告', attempt_id: 1 })

		const done = finishMessage(message, 'done')
		expect(done.parts).toEqual([expect.objectContaining({ type: 'final', text: '正式报告' })])
		expect(done.text).toBe('正式报告')
	})

	it('异 attempt 的前置文本在 final 前保留', () => {
		let message = createAssistantMessage()
		message = applyStreamEvent(message, { type: 'response_start', attempt_id: 1 })
		message = applyStreamEvent(message, { type: 'text', text: '过程说明', attempt_id: 1 })
		message = applyStreamEvent(message, { type: 'response_start', attempt_id: 2 })
		message = applyStreamEvent(message, { type: 'final', text: '正式报告', attempt_id: 2 })

		const done = finishMessage(message, 'done')
		expect(done.parts).toEqual([
			expect.objectContaining({ type: 'text', text: '过程说明' }),
			expect.objectContaining({ type: 'final', text: '正式报告' }),
		])
	})

	it('用户消息保留 seq、父节点与分支版本，供编辑和版本翻页使用', () => {
		const messages = messagesFromHistory([
			{ seq: 1, kind: 'input', text: '第一问', parentSeq: null },
			{ seq: 2, kind: 'final', text: '回答一' },
			{ seq: 3, kind: 'turn_end', text: '', stopReason: 'end_turn' },
			{
				seq: 5,
				kind: 'input',
				text: '第二问（新分支）',
				parentSeq: 2,
				version: { index: 1, count: 2, prevSeq: 4, nextSeq: null },
			},
		])
		expect(messages[0]).toMatchObject({ role: 'user', seq: 1, parentSeq: null })
		expect(messages[0]?.version).toBeUndefined()
		expect(messages[1]?.role).toBe('assistant')
		expect(messages[2]).toMatchObject({
			role: 'user',
			seq: 5,
			parentSeq: 2,
			version: { index: 1, count: 2, prevSeq: 4, nextSeq: null },
		})
	})

	it('最终报告独立分类，历史回放恢复成功与缺失终态', () => {
		const history: HarnessHistoryMessage[] = [
			{ seq: 1, turnId: 1, kind: 'input', text: '完成工作' },
			{ seq: 2, turnId: 1, kind: 'assistant', text: '准备中。' },
			{ seq: 3, turnId: 1, kind: 'final', text: '结果已验证。' },
			{ seq: 4, turnId: 1, kind: 'turn_end', text: '', stopReason: 'end_turn', elapsedMs: 2_500 },
		]
		const [user, assistant] = messagesFromHistory(history)
		expect(user?.role).toBe('user')
		// 历史中的 assistant 与 final 属不同记录，异 attempt 文本保留供回看。
		expect(assistant).toMatchObject({
			status: 'done',
			elapsedMs: 2_500,
			text: '准备中。结果已验证。',
			parts: [
				{ type: 'text', text: '准备中。' },
				{ type: 'final', text: '结果已验证。' },
			],
		})

		const [, missingFinal] = messagesFromHistory([
			{ seq: 1, turnId: 2, kind: 'input', text: '报告缺失' },
			{ seq: 2, turnId: 2, kind: 'assistant', text: '准备中。' },
			{ seq: 3, turnId: 2, kind: 'turn_end', text: '', stopReason: 'final_missing' },
		])
		expect(missingFinal?.status).toBe('final_missing')
		expect(missingFinal?.parts).toEqual([
			{ id: expect.any(String), type: 'text', text: '准备中。', seq: 2 },
		])
	})
})

describe('会话行状态投影', () => {
	it('运行时会话无论是否选中都显示绿色', () => {
		expect(sessionRowStatus('running', false)).toBe('running')
		expect(sessionRowStatus('completed', false)).toBe('completed')
		expect(sessionRowStatus('failed', false)).toBe('failed')
		expect(sessionRowStatus('running', true)).toBe('archived')
	})
})

describe('思考程度收敛', () => {
	it('排序时丢弃未知档位并按由弱到强排列', () => {
		expect(sortEfforts(['max', 'low', 'medium', 'bogus' as ThinkingLevel])).toEqual([
			'low',
			'medium',
			'max',
		])
	})

	it('未声明 effort 的模型允许全部可选档位，不含 ultra', () => {
		expect(selectableThinkingLevels).toEqual(['off', 'low', 'medium', 'high', 'xhigh', 'max'])
		expect(effortsForModel([])).toEqual(selectableThinkingLevels)
		expect(effectiveThinking([], 'high')).toBe('high')
		expect(DEFAULT_THINKING).toBe('max')
	})

	it('声明的档位剔除 ultra，未知或 ultra 收敛到最高可选档 max', () => {
		expect(effortsForModel(['low', 'ultra', 'max'])).toEqual(['low', 'max'])
		expect(effectiveThinking([], 'ultra')).toBe('max')
		expect(effectiveThinking(['low', 'ultra'], 'ultra')).toBe('low')
	})

	it('渠道模型条目里的参数映射到模型视图（含上下文、输出、推理强度、图片能力）', () => {
		expect(effortsFromConfig(['low', 'max', 'ultra', 'bogus'])).toEqual(['low', 'max'])
		expect(effortsFromConfig([])).toEqual([])
		expect(
			modelConfigFields({
				alias: 'm',
				upstream: 'u',
				context_window: 1000000,
				output_max: 64000,
				efforts: ['max'],
				capabilities: ['text', 'vision'],
			}),
		).toEqual({
			context_window: 1000000,
			output_max: 64000,
			efforts: ['max'],
			supports_vision: true,
		})
		expect(modelConfigFields('m')).toEqual({
			context_window: 0,
			output_max: 0,
			efforts: [],
			supports_vision: false,
		})
	})

	it('受支持的当前档位保持不变', () => {
		expect(effectiveThinking(['low', 'medium', 'high'], 'medium')).toBe('medium')
	})

	it('不受支持时收敛到最高档位', () => {
		expect(effectiveThinking(['low', 'medium', 'max'], 'xhigh')).toBe('max')
		expect(effectiveThinking(['low', 'medium', 'max'], 'off')).toBe('max')
	})
})

describe('上下文用量估算', () => {
	it('按角色与 part 拆分输入、输出与推理', () => {
		const user = createUserMessage('12345678')
		const assistant = applyStreamEvent(
			applyStreamEvent(createAssistantMessage(), {
				type: 'reasoning',
				text: '1234',
				attempt_id: 1,
			}),
			{ type: 'text', text: '12345678', attempt_id: 1 },
		)
		expect(estimateUsage([user, assistant])).toEqual({
			inputTokens: 2,
			outputTokens: 2,
			reasoningTokens: 1,
		})
	})
})

describe('会话选项展示', () => {
	it('经过时间按分钟、小时、天收敛', () => {
		const now = Date.UTC(2026, 0, 2, 12, 0, 0)
		expect(formatSessionAge(now - 4 * 60_000, now)).toBe('4m')
		expect(formatSessionAge(now - (60 + 24) * 60_000, now)).toBe('1h')
		expect(formatSessionAge(now - 26 * 60 * 60_000, now)).toBe('1d')
		expect(formatSessionAge(null, now)).toBe('')
	})
})

function sessionSummary(
	overrides: Partial<HarnessSessionSummary> & { session_id: string },
): HarnessSessionSummary {
	return {
		cwd: '/home/dev/project',
		repo_root: '/home/dev/project',
		title: null,
		archived: false,
		pinned: false,
		status: 'idle',
		last_stop: null,
		last_active_at: 0,
		workspace_id: null,
		...overrides,
	}
}

describe('会话树目录拆分', () => {
	it('按仓库根聚合，没有仓库时退回工作目录', () => {
		const groups = splitSessionsByDirectory([
			sessionSummary({
				session_id: 'a',
				cwd: '/repo/worktree/a',
				repo_root: '/repo',
			}),
			sessionSummary({
				session_id: 'b',
				cwd: '/repo/sub',
				repo_root: '/repo',
			}),
			sessionSummary({
				session_id: 'c',
				cwd: '/other/dir',
				repo_root: null,
			}),
		])
		expect(groups.map((group) => group.key)).toEqual(['/repo', '/other/dir'])
		expect(groups[0]?.label).toBe('repo')
		expect(groups[0]?.sessions.map((session) => session.session_id)).toEqual(['a', 'b'])
		expect(groups[1]?.sessions.map((session) => session.session_id)).toEqual(['c'])
	})

	it('保留后端最近活动顺序，组间与组内都不重排', () => {
		const list = [
			sessionSummary({ session_id: 'new', last_active_at: null }),
			sessionSummary({
				session_id: 'updated',
				cwd: '/repo/sub',
				repo_root: '/repo',
				last_active_at: 300,
			}),
			sessionSummary({
				session_id: 'other',
				cwd: '/other/dir',
				repo_root: null,
				last_active_at: 200,
			}),
			sessionSummary({
				session_id: 'older',
				cwd: '/repo/worktree/older',
				repo_root: '/repo',
				last_active_at: 100,
			}),
		]
		const groups = splitSessionsByDirectory(list)
		expect(groups.map((group) => group.key)).toEqual(['/home/dev/project', '/repo', '/other/dir'])
		expect(groups.flatMap((group) => group.sessions.map((session) => session.session_id))).toEqual([
			'new',
			'updated',
			'older',
			'other',
		])
		expect(list.map((session) => session.session_id)).toEqual(['new', 'updated', 'other', 'older'])
	})

	it('空列表返回空拆分结果', () => {
		expect(splitSessionsByDirectory([])).toEqual([])
	})
})
