import { afterEach, describe, expect, it, vi } from 'vitest'
import { TRANSCRIPT_FADE_MS, TranscriptTransition } from './transcript_transition.svelte.js'

afterEach(() => {
	vi.useRealTimers()
	vi.unstubAllGlobals()
})

describe('TranscriptTransition', () => {
	it('hide 立即透明隐藏，并在淡出时长结束后才完成', async () => {
		vi.useFakeTimers()
		const transition = new TranscriptTransition()
		let finished = false
		const hiding = transition.hide().then(() => {
			finished = true
		})

		expect(transition.hidden).toBe(true)
		await vi.advanceTimersByTimeAsync(TRANSCRIPT_FADE_MS - 1)
		expect(finished).toBe(false)
		await vi.advanceTimersByTimeAsync(1)
		await hiding
		expect(finished).toBe(true)
		expect(transition.hidden).toBe(true)
	})

	it('reveal 等待绘制一帧后才恢复显示', async () => {
		vi.useFakeTimers()
		const frames: (() => void)[] = []
		vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => {
			frames.push(() => callback(0))
			return frames.length
		})
		const transition = new TranscriptTransition()
		const hiding = transition.hide()
		await vi.advanceTimersByTimeAsync(TRANSCRIPT_FADE_MS)
		await hiding

		const revealing = transition.reveal()
		// reveal 先 await tick()（一个微任务）再注册下一帧回调，刷新到回调注册为止。
		for (let index = 0; index < 4 && frames.length === 0; index += 1) {
			await Promise.resolve()
		}
		expect(transition.hidden).toBe(true)
		expect(frames).toHaveLength(1)

		frames[0]!()
		await revealing
		expect(transition.hidden).toBe(false)
	})

	it('已隐藏时重复 hide 立即返回，旧 reveal 被新 hide 取代', async () => {
		vi.useFakeTimers()
		const transition = new TranscriptTransition()
		const firstHide = transition.hide()
		const secondHide = transition.hide()
		await secondHide
		expect(transition.hidden).toBe(true)
		await vi.advanceTimersByTimeAsync(TRANSCRIPT_FADE_MS)
		await firstHide

		const revealing = transition.reveal()
		await transition.hide()
		await revealing
		expect(transition.hidden).toBe(true)
	})

	it('loading 只在隐藏期间置位，reveal 同时关闭隐藏与加载态', async () => {
		vi.useFakeTimers()
		vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => {
			callback(0)
			return 1
		})
		const transition = new TranscriptTransition()
		const hiding = transition.hide({ loading: true })
		expect(transition.hidden).toBe(true)
		expect(transition.loading).toBe(true)
		await vi.advanceTimersByTimeAsync(TRANSCRIPT_FADE_MS)
		await hiding

		await transition.reveal()
		expect(transition.hidden).toBe(false)
		expect(transition.loading).toBe(false)
	})

	it('wait: false 跳过淡出等待，直接隐藏并立即返回', async () => {
		vi.useFakeTimers()
		const transition = new TranscriptTransition()
		let finished = false
		const hiding = transition.hide({ wait: false }).then(() => {
			finished = true
		})
		expect(transition.hidden).toBe(true)
		expect(transition.loading).toBe(false)
		await Promise.resolve()
		expect(finished).toBe(true)
		await hiding
	})
})
