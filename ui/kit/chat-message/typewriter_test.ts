import { describe, expect, it } from 'vitest'
import { typewriterTick } from './typewriter.js'

describe('typewriterTick', () => {
	it('按基础速度推进', () => {
		expect(typewriterTick(0, 100, 100, { baseCharsPerSecond: 100 })).toEqual({
			revealed: 10,
			done: false,
		})
	})

	it('积压越多速度越快', () => {
		const short = typewriterTick(0, 10, 100, { baseCharsPerSecond: 10, catchUpSeconds: 1 })
		const long = typewriterTick(0, 1000, 100, { baseCharsPerSecond: 10, catchUpSeconds: 1 })
		expect(long.revealed).toBeGreaterThan(short.revealed)
	})

	it('永不越过目标且不回退', () => {
		expect(typewriterTick(95, 100, 1000)).toEqual({ revealed: 100, done: true })
		expect(typewriterTick(120, 100, 100)).toEqual({ revealed: 100, done: true })
	})

	it('每帧至少推进一个字符', () => {
		expect(typewriterTick(0, 10, 0, { baseCharsPerSecond: 1 }).revealed).toBe(1)
	})
})
