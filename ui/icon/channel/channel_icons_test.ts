import { describe, expect, it } from 'vitest'
import { channelIconFor, channelIdForIcon, resolveChannelPreset } from './channel_icons.js'

describe('Harness 渠道图标映射', () => {
	it('保留既有设置键并返回 LLM 图标目录值', () => {
		expect(resolveChannelPreset('gpt', 0)).toMatchObject({ id: 'gpt', icon: 'gpt' })
		expect(resolveChannelPreset('claude', 0)).toMatchObject({ id: 'claude', icon: 'claude' })
		expect(resolveChannelPreset('kimi', 0)).toMatchObject({ id: 'kimi', icon: 'kimi' })
	})

	it('未知设置键回退到渠道序号对应的 LLM 图标', () => {
		expect(resolveChannelPreset('unknown', 2).icon).toBe('gemini')
	})

	it('模型标记与厂商回退标记都直接映射回稳定键', () => {
		expect(channelIdForIcon('gpt')).toBe('gpt')
		expect(channelIdForIcon('openai')).toBe('gpt')
		expect(channelIdForIcon('nvidia')).toBe('nvidia')
		expect(channelIdForIcon('none')).toBe('none')
		expect(channelIdForIcon('unknown-icon')).toBe('none')
	})

	it('厂商回退标记可以独立保存并恢复', () => {
		expect(resolveChannelPreset('nvidia', 0)).toMatchObject({ id: 'nvidia', icon: 'nvidia' })
		expect(channelIconFor('nvidia', 0)).toBe('nvidia')
	})

	it('稳定键缺失或为占位项时返回可渲染的图标名', () => {
		expect(channelIconFor(undefined, 0)).toBe('gpt')
		expect(channelIconFor('none', 0)).toBe('none')
	})
})
