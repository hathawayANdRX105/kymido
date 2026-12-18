export const OTP_DEFAULT_LENGTH = 6

/** Keep only ASCII digits from a typed or pasted code. */
export function onlyDigits(text: string): string {
	return text.replace(/[^0-9]/g, '')
}

/** Keep one character per position, including empty cells. */
export function otpCells(value: string, length = OTP_DEFAULT_LENGTH): string[] {
	return Array.from({ length }, (_, index) => onlyDigits(value[index] ?? '').slice(0, 1))
}

/** Update one position without shifting later digits when a cell is cleared. */
export function replaceOtpDigit(
	value: string,
	index: number,
	digit: string,
	length = OTP_DEFAULT_LENGTH,
): string {
	const cells = otpCells(value, length)
	if (index < 0 || index >= length) return cells.map((cell) => cell || ' ').join('')
	cells[index] = onlyDigits(digit).slice(0, 1)
	return cells.map((cell) => cell || ' ').join('')
}
