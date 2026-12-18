import { describe, expect, it } from 'vitest'
import { onlyDigits, otpCells, replaceOtpDigit } from './otp.js'

describe('验证码输入行为', () => {
	it('仅保留 ASCII 数字并按顺序移除格式和其他字符', () => {
		expect(onlyDigits('12ab-34 5x6')).toBe('123456')
		expect(onlyDigits('no digits')).toBe('')
		expect(onlyDigits('')).toBe('')
		expect(onlyDigits('１２３456')).toBe('456')
	})

	it('清空中间格时保留后续数字的原位置', () => {
		const cleared = replaceOtpDigit('123456', 2, '')
		expect(otpCells(cleared)).toEqual(['1', '2', '', '4', '5', '6'])
		expect(replaceOtpDigit(cleared, 2, '9')).toBe('129456')
	})

	it('编辑任意空格时不会将数字移至开头', () => {
		expect(otpCells(replaceOtpDigit('', 4, '8'))).toEqual(['', '', '', '', '8', ''])
		expect(otpCells(replaceOtpDigit('123456', 0, ''))).toEqual(['', '2', '3', '4', '5', '6'])
	})
})
