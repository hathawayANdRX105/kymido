import { describe, expect, it } from 'vitest'
import { sessionMatrixEffect } from './session_matrix.js'

describe('会话状态 → 状态点阵', () => {
	it('running 跟随实时阶段，没有阶段时回落 syncing', () => {
		expect(sessionMatrixEffect('running', 'thinking')).toBe('thinking')
		expect(sessionMatrixEffect('running', 'writing')).toBe('writing')
		expect(sessionMatrixEffect('running', 'coding')).toBe('coding')
		expect(sessionMatrixEffect('running', 'syncing')).toBe('syncing')
		expect(sessionMatrixEffect('running')).toBe('syncing')
	})

	it('终态与空闲映射', () => {
		expect(sessionMatrixEffect('blocked')).toBe('searching')
		expect(sessionMatrixEffect('completed')).toBe('done')
		expect(sessionMatrixEffect('failed')).toBe('error')
		expect(sessionMatrixEffect('final_missing')).toBe('error')
		expect(sessionMatrixEffect('max_iters')).toBe('error')
		expect(sessionMatrixEffect('idle')).toBe('idle')
		expect(sessionMatrixEffect('cancelled')).toBe('idle')
		expect(sessionMatrixEffect('archived')).toBe('idle')
	})
})
