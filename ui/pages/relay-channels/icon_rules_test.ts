import { describe, expect, it } from 'vitest'
import { DEFAULT_ICON_RULES, matchLlmIcon, normalizeToken, parseIconRules } from './icon_rules.js'

describe('LLM 图标归一', () => {
	// Purpose：归一口径统一：去中文、分隔符归一成 -、全小写。
	// Scenario：中英混排与不同分隔风格的型号名。
	// Acceptance：DeepSeek-V3 → deepseek-v3，通义 → 空，GLM_4.5 → glm-4.5。
	it('去中文、去分隔符变体并全小写', () => {
		expect(normalizeToken('DeepSeek-V3')).toBe('deepseek-v3')
		expect(normalizeToken('通义千问')).toBe('')
		expect(normalizeToken('GLM_4.5')).toBe('glm-4.5')
		expect(normalizeToken('  ds  ')).toBe('ds')
		expect(normalizeToken('DS 2.5')).toBe('ds-2.5')
	})
})

describe('LLM 图标相似度匹配', () => {
	// Purpose：同一模型的简写/错拼大小写都收敛到同一个图标。
	// Scenario：deepseek / ds / DeepSeek / DS 四种写法。
	// Acceptance：全部命中 deepseek。
	it('deepseek 的多种写法都命中同一图标', () => {
		for (const name of ['deepseek', 'ds', 'DeepSeek', ' DS ']) {
			expect(matchLlmIcon(null, name)).toBe('deepseek')
		}
	})

	// Purpose：型号后缀按词元边界剥掉（「型号删除」），不再要求全等。
	// Scenario：带版本/能力后缀的长型号名。
	// Acceptance：前缀词元命中即返回，短词元不做裸前缀匹配防误配。
	it('型号后缀按词元边界剥离，短词元不做裸前缀匹配', () => {
		expect(matchLlmIcon(null, 'deepseek-v3-240123')).toBe('deepseek')
		expect(matchLlmIcon(null, 'qwen2.5-coder-32b')).toBe('qwen')
		expect(matchLlmIcon(null, 'claude-sonnet-4-5')).toBe('claude')
		expect(matchLlmIcon(null, 'glm-4.5-air')).toBe('glm')
		// 前缀相似但不同族：yiran 不是 yi，裸 dsxx 不乱命中。
		expect(matchLlmIcon(null, 'yiran-large')).toBe('none')
	})

	// Purpose：显式保存的图标压过名称推断；无名无图回落 none。
	// Scenario：llm_icon 已配置，与名称推断冲突；空名。
	// Acceptance：保存值优先，空名返回 none。
	it('保存的图标优先，空名回落 none', () => {
		expect(matchLlmIcon('gpt', 'deepseek-chat')).toBe('gpt')
		expect(matchLlmIcon(null, '')).toBe('none')
		expect(matchLlmIcon('none', 'deepseek-chat')).toBe('none')
	})

	// Purpose：openrouter 一类聚合前缀只比对最后一段。
	// Scenario：provider/model 形态的路由模型名。
	// Acceptance：尾段命中即返回。
	it('provider/model 只比对尾段', () => {
		expect(matchLlmIcon(null, 'deepseek/deepseek-chat-v3')).toBe('deepseek')
		expect(matchLlmIcon(null, 'openrouter/anthropic/claude-3.5-sonnet')).toBe('claude')
	})

	// Purpose：预设规则可积累并压过内置默认。
	// Scenario：自定义规则把 sms 映射到 spark，先于默认表命中。
	// Acceptance：预设规则先命中，坏 JSON 解析为空数组。
	it('预设规则排在默认之前，坏 JSON 回落空', () => {
		const rules = [...parseIconRules('[{"icon":"spark","tokens":["sms","讯飞"]}]'), ...DEFAULT_ICON_RULES]
		expect(matchLlmIcon(null, 'sms-1', rules)).toBe('spark')
		expect(parseIconRules('not json')).toEqual([])
		expect(parseIconRules('{"a":1}')).toEqual([])
		expect(parseIconRules('[{"icon":"trash-2","tokens":["x"]},{"tokens":["y"]}]')).toEqual([])
	})
})
