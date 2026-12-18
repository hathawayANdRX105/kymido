import { describe, expect, it } from 'vitest'
import { cn } from './utils.js'

describe('cn 类名拼接', () => {
	// Purpose：验证类名合并器保留每一个互不冲突的工具类。
	// Scenario：一次调用混合了一个布局工具类与若干条件假值条目。
	// Acceptance：只有真值类名得以保留，且保持原有顺序。
	it('保留真值类名并丢弃假值条目', () => {
		expect(cn('flex', undefined, false, 'gap-2')).toBe('flex gap-2')
	})

	// Purpose：验证 Tailwind 字号冲突被合并，同时保留独立的文字颜色。
	// Scenario：同一个字号工具类组以不同值传入，另含一类文字颜色。
	// Acceptance：后传字号胜出，文字颜色仍保留。
	it('让后一个 Tailwind 字号胜出并保留文字颜色', () => {
		expect(cn('px-2', 'px-4')).toBe('px-4')
		expect(cn('text-sm', 'text-lg')).toBe('text-lg')
		expect(cn('text-sm text-muted-foreground', 'text-xl')).toBe('text-muted-foreground text-xl')
	})
	// Purpose：验证对象与数组输入遵循 clsx 语义。
	// Scenario：一次调用传入一个条件对象与一个嵌套数组。
	// Acceptance：启用的键与被展平的数组条目以空格连接。
	it('展平对象与数组输入', () => {
		expect(cn({ block: true, hidden: false }, ['font-medium', ['tracking-tight']])).toBe(
			'block font-medium tracking-tight',
		)
	})
})
