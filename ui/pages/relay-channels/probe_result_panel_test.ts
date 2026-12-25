// 测活回复面板：展示状态、模型、耗时与模型回复（或错误）。
import { describe, expect, it, vi } from 'vitest'
import type { ComponentInternals, Snippet } from 'svelte'
import { render } from 'svelte/server'
import type { MonitorProbeResultDto } from '$api'
import ProbeResultPanel from './probe_result_panel.svelte'

type ChildProps = { children?: Snippet & ((internals: ComponentInternals) => void) }

vi.mock('$kit/badge/index.js', () => ({
	Badge: (renderer: { push: () => void; pop: () => void }, props: ChildProps) => {
		props.children?.(renderer as unknown as ComponentInternals)
		return {}
	},
}))

const okResult: MonitorProbeResultDto = {
	ok: true,
	status: 'ok',
	status_code: 200,
	latency_ms: 42,
	model: 'gpt-4o-mini',
	error_msg: '',
	reply: '我是模型回复。',
}

describe('测活回复面板', () => {
	// Purpose：测活成功后，模型回复放在面板里展示。
	// Scenario：result 带 reply、模型名与耗时。
	// Acceptance：面板含 OK、模型名、耗时与回复正文。
	it('成功结果展示状态、模型、耗时与回复', () => {
		const body = render(ProbeResultPanel, { props: { result: okResult } }).body
		expect(body).toContain('probe-result')
		expect(body).toContain('OK')
		expect(body).toContain('gpt-4o-mini')
		expect(body).toContain('42 ms')
		expect(body).toContain('我是模型回复。')
	})

	// Purpose：失败结果展示错误信息（无回复时）。
	// Scenario：result.ok=false 带 error_msg。
	// Acceptance：面板含 ERR 与错误文本。
	it('失败结果展示错误信息', () => {
		const failed: MonitorProbeResultDto = {
			...okResult,
			ok: false,
			error_msg: 'HTTP 401: invalid key',
			reply: '',
		}
		const body = render(ProbeResultPanel, { props: { result: failed } }).body
		expect(body).toContain('ERR')
		expect(body).toContain('HTTP 401: invalid key')
		expect(body).not.toContain('我是模型回复。')
	})

	// Purpose：请求本身失败（未拿到响应）也放进面板。
	// Scenario：error 给出错误文本、result 为 null。
	// Acceptance：面板显示错误文本。
	it('请求失败展示错误面板', () => {
		const body = render(ProbeResultPanel, { props: { result: null, error: '网络请求失败' } }).body
		expect(body).toContain('probe-result')
		expect(body).toContain('网络请求失败')
	})

	// Purpose：没有结果也没有错误时不渲染面板。
	// Scenario：初始状态。
	// Acceptance：正文为空（没有 probe-result）。
	it('无结果时不渲染面板', () => {
		const body = render(ProbeResultPanel, { props: { result: null, error: null } }).body
		expect(body).not.toContain('probe-result')
	})
})
