import { describe, expect, it } from 'vitest'
import { render } from 'svelte/server'
import AssistantMessage from './assistant_message.svelte'
import ChainGroupHost from '../../../tests/chain_host_test.svelte'
import ChainStepHost from '../../../tests/chain_step_host_test.svelte'
import ChainWorkHost from '../../../tests/chain_work_host_test.svelte'
import { ActivityIcon } from '$ui/icon/animated/activity/index.js'
import { GLYPH_LOADERS } from '$ui/icon/common/glyphs.js'
import { chainRailAt, railHasIn, railHasOut } from '$kit/chain-of-thought/rail.js'
import { toolIconOf } from './tool_icons.js'
import {
	activityOfPart,
	buildChainWork,
	chainWorkCounts,
	countChainParts,
	goalCommandOf,
	parseToolArgs,
} from './chain_work.js'
import type { ChainPart } from './chain_phase.js'
import type { ChatMessage, ChatToolPart } from './types.js'

function tool(
	id: string,
	name: string,
	input: string,
	status: ChatToolPart['tool']['status'] = 'completed',
	kind: ChatToolPart['tool']['kind'] = 'other',
): ChatToolPart {
	return {
		id,
		type: 'tool',
		tool: {
			id,
			name,
			kind,
			title: `${name} ${input}`,
			status,
			input,
		},
	}
}

function reasoning(id: string, text = '想一下'): ChainPart {
	return { id, type: 'reasoning', text }
}

describe('工具参数解析', () => {
	it('实时流 JSON 与历史 key: value 文本都能解析为对象', () => {
		expect(parseToolArgs('{"action":"focus_next","title":"读认证","brief":"先看入口"}')).toEqual({
			action: 'focus_next',
			title: '读认证',
			brief: '先看入口',
		})
		expect(parseToolArgs('action: focus_next\ntitle: 读认证\nbrief: 先看入口')).toEqual({
			action: 'focus_next',
			title: '读认证',
			brief: '先看入口',
		})
		expect(parseToolArgs('count: 20')).toEqual({ count: 20 })
		expect(parseToolArgs('')).toBeNull()
	})

	it('goal 调用解析成结构化命令；其他工具返回 null', () => {
		const command = goalCommandOf(tool('g1', 'goal', '{"action":"focus_next","title":"读代码","brief":"看入口"}').tool)
		expect(command).toEqual({ action: 'focus_next', title: '读代码', brief: '看入口' })
		expect(goalCommandOf(tool('b1', 'bash', '{"command":"ls"}').tool)).toBeNull()
	})
})

describe('按 goal / focus 分组工作记录', () => {
	const parts: ChainPart[] = [
		tool('g0', 'goal', '{"action":"set","title":"修登录超时","brief":"主线目标"}'),
		reasoning('r0', '先了解结构'),
		tool('g1', 'goal', '{"action":"focus_next","title":"读认证客户端","brief":"定位超时点"}'),
		reasoning('r1', '检查 auth 模块'),
		tool('t1', 'read', '{"path":"src/auth.ts"}', 'completed', 'read'),
		tool('t2', 'grep', '{"pattern":"timeout"}', 'failed', 'search'),
		tool('g2', 'goal', '{"action":"focus_extend","count":20}'),
		tool('g3', 'goal', '{"action":"focus_next","title":"写修复"}'),
		tool('t3', 'write', '{"path":"src/auth.ts"}', 'completed', 'edit'),
		tool('g4', 'goal', '{"action":"done"}', 'completed', 'completion'),
	]

	it('goal 与每个 focus 切出一个折叠组，goal 状态更新到 done', () => {
		const work = buildChainWork(parts, 'done')
		expect(work.goal).toEqual({ title: '修登录超时', brief: '主线目标', status: 'done' })
		expect(work.groups.map((group) => [group.kind, group.title, group.brief, group.status])).toEqual([
			['intro', '', '', 'superseded'],
			['focus', '读认证客户端', '定位超时点', 'superseded'],
			['focus', '写修复', '', 'done'],
		])
		expect(work.groups[1]?.parts.map((part) => part.id)).toEqual(['r1', 't1', 't2', 'g2'])
		expect(work.groups[2]?.parts.map((part) => part.id)).toEqual(['t3', 'g4'])
	})

	it('统计只计算工作工具与思考，goal 状态调用不计入工具次数', () => {
		const work = buildChainWork(parts, 'done')
		expect(chainWorkCounts(work)).toEqual({ reasoning: 2, tools: 3, failedTools: 1, focuses: 2 })
		expect(countChainParts(work.groups[0]?.parts ?? [])).toEqual({ reasoning: 1, tools: 0, failedTools: 0 })
	})

	it('流式期间当前 focus 处于 active，结束后随消息状态收尾', () => {
		const streamingParts = parts.slice(0, 9)
		const streaming = buildChainWork(streamingParts, 'streaming')
		expect(streaming.groups.at(-1)?.status).toBe('active')
		expect(streaming.groups.at(-1)?.title).toBe('写修复')
		expect(streaming.goal?.status).toBe('active')

		const stopped = buildChainWork(streamingParts, 'stopped')
		expect(stopped.groups.at(-1)?.status).toBe('cancelled')
	})
})

describe('竖直导轨分段', () => {
	it('首项只向下、末项只向上、中间双向，单项不画线', () => {
		expect(chainRailAt(0, 1)).toBe('none')
		expect(chainRailAt(0, 2)).toBe('out')
		expect(chainRailAt(1, 2)).toBe('in')
		expect(chainRailAt(0, 3)).toBe('out')
		expect(chainRailAt(1, 3)).toBe('both')
		expect(chainRailAt(2, 3)).toBe('in')
		expect(railHasIn('out')).toBe(false)
		expect(railHasIn('both')).toBe(true)
		expect(railHasOut('in')).toBe(false)
		expect(railHasOut('both')).toBe(true)
	})
})

describe('活动指示映射', () => {
	it('搜索→雷达，正文→书写，读写/执行→尖括号', () => {
		expect(activityOfPart(tool('s', 'grep', '{}', 'running', 'search'))).toBe('searching')
		expect(activityOfPart({ id: 'x', type: 'text', text: '说明' })).toBe('writing')
		expect(activityOfPart(tool('e', 'write', '{}', 'running', 'edit'))).toBe('coding')
		expect(activityOfPart(tool('r', 'read', '{}', 'running', 'read'))).toBe('coding')
		expect(activityOfPart(reasoning('r'))).toBeNull()
	})
})

describe('独特工具图标与条目', () => {
	it('goal/keyframe/keyframe-plus-in/help-square-rounded/bright-star/report-search 图标都登记在 pulsoicon 字形加载表', () => {
		for (const name of [
			'goal',
			'keyframe',
			'keyframe-plus-in',
			'help-square-rounded',
			'bright-star',
			'report-search',
		]) {
			expect(GLYPH_LOADERS[name], name).toBeTypeOf('function')
		}
		const base = { id: 't', kind: 'other' as const, title: '', status: 'completed' as const }
		expect(toolIconOf({ ...base, name: 'goal', input: '{"action":"focus_extend"}' })).toBe(
			'keyframe-plus-in',
		)
		expect(toolIconOf({ ...base, name: 'goal', input: '{"action":"done"}' })).toBe('goal')
		expect(toolIconOf({ ...base, name: 'help' })).toBe('help-square-rounded')
		expect(toolIconOf({ ...base, name: 'context' })).toBe('bright-star')
		expect(toolIconOf({ ...base, name: 'session_history' })).toBe('report-search')
		expect(toolIconOf({ ...base, name: 'grep', kind: 'search' })).toBe('search')
	})

	it('SSR 输出条目类型标记，独特条目可以被样式与测试定位', () => {
		const message: ChatMessage = {
			id: 'a1',
			role: 'assistant',
			text: '',
			status: 'done',
			parts: [
				tool('g0', 'goal', '{"action":"set","title":"修登录超时"}'),
				tool('g1', 'goal', '{"action":"focus_next","title":"读认证客户端"}'),
				tool('h1', 'help', '{"action":"query","tool":"goal"}'),
				tool('c1', 'context', '{"action":"write","section":"objective"}'),
				tool('s1', 'session_history', '{"action":"summary"}'),
			],
		}
		const { body } = render(AssistantMessage, { props: { message } })
		// 头部显示 goal；列表展开后第一个节点也是 goal 折叠行。
		expect(body).toContain('data-chain-goal')
		expect(body).toContain('修登录超时')
		expect(body).toContain('data-chain-header')
		// 运行中列表第一个节点是 goal 折叠行。
		const liveList = render(ChainWorkHost, {
			props: { work: buildChainWork(message.parts as ChainPart[], 'streaming'), streaming: true },
		})
		expect(liveList.body).toContain('data-entry-kind="goal-target"')
	})

	it('运行中的焦点组默认展开条目，完成后的焦点组默认收起', () => {
		const work = buildChainWork(
			[
				tool('g1', 'goal', '{"action":"focus_next","title":"搜索"}'),
				tool('s1', 'grep', '{"pattern":"x"}', 'running', 'search'),
			],
			'streaming',
		)
		const group = work.groups[0]!
		const live = render(ChainGroupHost, { props: { group, streaming: true } })
		expect(live.body).toContain('data-entry-kind')
		expect(live.body).toContain('grep')

		const doneWork = buildChainWork(
			[
				tool('g1', 'goal', '{"action":"focus_next","title":"搜索"}'),
				tool('s1', 'grep', '{"pattern":"x"}', 'completed', 'search'),
			],
			'done',
		)
		const done = render(ChainGroupHost, { props: { group: doneWork.groups[0]!, streaming: false } })
		expect(done.body).toContain('搜索')
		expect(done.body).not.toContain('data-entry-kind')
		expect(done.body).not.toContain('data-group-trailing')
	})

	it('展开后子条目回到同一图标列，与父行接成同一条竖线', () => {
		const work = buildChainWork(
			[
				tool('g1', 'goal', '{"action":"focus_next","title":"搜索"}'),
				tool('s1', 'grep', '{"pattern":"x"}', 'running', 'search'),
				tool('t1', 'read', '{"path":"a.ts"}', 'completed', 'read'),
			],
			'streaming',
		)
		const live = render(ChainGroupHost, { props: { group: work.groups[0]!, streaming: true } })
		// 焦点行展开后有向下的段；子条目回到同一列，首条上下都有、末条只向上。
		expect(live.body).toContain('data-chain-rail="out"')
		expect((live.body.match(/data-chain-rail="in"/g) ?? []).length).toBeGreaterThanOrEqual(2)
	})

	it('展开的详情面板在内容列里，不占用图标列，不遮挡竖线', () => {
		const panel = render(ChainStepHost, { props: { nested: false } })
		const belowAt = panel.body.indexOf('data-chain-below')
		const bodyAt = panel.body.indexOf('data-panel-body')
		// 面板落在 ChainRow 的 below 里（内容列，x=24 起），图标列里只有导轨与图标。
		expect(belowAt).toBeGreaterThan(-1)
		expect(bodyAt).toBeGreaterThan(belowAt)
		expect(panel.body.slice(0, belowAt)).not.toContain('data-panel-body')
	})

	it('嵌套子条目在整行之外展开，不落入内容列的面板', () => {
		const nested = render(ChainStepHost, { props: { nested: true } })
		expect(nested.body).not.toContain('data-chain-below')
		expect(nested.body).toContain('data-panel-body')
	})

	it('焦点展开时完整标题与简要换行，收起时单行省略', () => {
		const longTitle = '读取认证客户端并核对重试与超时叠加逻辑的完整调用链'
		const longBrief = '定位超时与重试分支，检查 timeout/retry 默认值与退避策略'
		const parts: ChainPart[] = [
			tool('g1', 'goal', `{"action":"focus_next","title":"${longTitle}","brief":"${longBrief}"}`),
			tool('s1', 'grep', '{"pattern":"x"}', 'running', 'search'),
		]
		const live = render(ChainGroupHost, {
			props: { group: buildChainWork(parts, 'streaming').groups[0]!, streaming: true },
		})
		const openSummary = live.body.slice(live.body.indexOf('data-focus-summary') - 200)
		expect(openSummary).toContain('break-words')
		expect(openSummary).toContain(longTitle)
		expect(openSummary).toContain(longBrief)

		const done = render(ChainGroupHost, {
			props: { group: buildChainWork(parts, 'done').groups[0]!, streaming: false },
		})
		const closedSummary = done.body.slice(done.body.indexOf('data-focus-summary') - 200)
		expect(closedSummary).toContain('truncate')
	})

	it('help / context / session_history 与 goal 状态条目各有自己的条目类型标记', () => {
		const work = buildChainWork(
			[
				tool('g1', 'goal', '{"action":"focus_next","title":"查工具"}'),
				tool('h1', 'help', '{"action":"query","tool":"goal"}'),
				tool('c1', 'context', '{"action":"write","section":"objective"}'),
				tool('s1', 'session_history', '{"action":"summary"}'),
				tool('g2', 'goal', '{"action":"focus_extend","count":20}'),
			],
			'streaming',
		)
		const { body } = render(ChainGroupHost, { props: { group: work.groups[0]!, streaming: true } })
		for (const kind of ['help', 'context', 'session_history', 'goal']) {
			expect(body).toContain(`data-entry-kind="${kind}"`)
		}
	})
})

describe('活动指示动画图标', () => {
	it('三种活动各自渲染独立的数据标记', () => {
		expect(render(ActivityIcon, { props: { kind: 'searching' } }).body).toContain('searching-radar')
		expect(render(ActivityIcon, { props: { kind: 'writing' } }).body).toContain('writing-lines')
		expect(render(ActivityIcon, { props: { kind: 'coding' } }).body).toContain('coding-brackets')
	})
})

describe('完成后头部布局', () => {
	it('头部只有一行 goal，统计与耗时跟随最终回复', () => {
		const message: ChatMessage = {
			id: 'a3',
			role: 'assistant',
			text: '已修好。',
			status: 'done',
			elapsedMs: 38_000,
			parts: [
				tool('g0', 'goal', '{"action":"set","title":"修登录超时"}'),
				reasoning('r1'),
				tool('t1', 'read', '{"path":"a.ts"}', 'completed', 'read'),
				{ id: 'f1', type: 'final', text: '已修好。' },
			],
		}
		const { body } = render(AssistantMessage, { props: { message } })
		const goalAt = body.indexOf('data-chain-goal')
		const finalAt = body.indexOf('已修好。')
		const statsAt = body.indexOf('data-chain-stats')
		expect(goalAt).toBeGreaterThan(-1)
		expect(body.slice(goalAt)).toContain('修登录超时')
		// 统计与耗时跟随最终回复：在正文之后，不在头部那一行。
		expect(finalAt).toBeGreaterThan(goalAt)
		expect(statsAt).toBeGreaterThan(finalAt)
		expect(body.slice(statsAt)).toContain('38')
	})
})

describe('运行中头部显示 focus 作为最新进度', () => {
	it('流式期间行 2 显示当前 focus，行 1 不显示完成统计', () => {
		const message: ChatMessage = {
			id: 'a2',
			role: 'assistant',
			text: '',
			status: 'streaming',
			parts: [
				tool('g0', 'goal', '{"action":"set","title":"修登录超时"}'),
				tool('g1', 'goal', '{"action":"focus_next","title":"读认证客户端","brief":"定位超时点"}'),
				reasoning('r1'),
			],
		}
		const { body } = render(AssistantMessage, { props: { message } })
		const progress = body.slice(body.indexOf('data-chain-progress'))
		expect(progress).toContain('读认证客户端')
		expect(progress).toContain('定位超时点')
		// 运行中头部只有一行：焦点进度与耗时都在这一行里。
		expect(body).not.toContain('data-chain-stats')
	})
})
