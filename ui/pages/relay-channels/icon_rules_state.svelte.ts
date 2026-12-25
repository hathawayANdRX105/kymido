// 图标匹配规则的加载态：预设（llm.icon_rules）与内置默认合成一张匹配表。
// 规则存库里、随预设抽屉积累；这里懒加载一次，订阅它的 UI（渠道模型卡片、
// 模型菜单卡片）自动更新。SSR/测试环境（无 window）不发请求，只用内置默认。
import { listPresets } from '$api'
import { DEFAULT_ICON_RULES, parseIconRules, type LlmIconRule } from './icon_rules.js'

class IconRulesState {
	/** 预设里的自定义规则（排在内置默认之前）。 */
	rules = $state.raw<LlmIconRule[]>([])
	loading = $state(false)
	#requested = false

	/** 合成后的匹配表：预设规则优先，内置默认兜底。 */
	get all(): readonly LlmIconRule[] {
		return this.rules.length > 0 ? [...this.rules, ...DEFAULT_ICON_RULES] : DEFAULT_ICON_RULES
	}

	/** 首次触发加载；失败保持内置默认，不打断页面。 */
	async ensureLoaded(): Promise<void> {
		if (this.#requested || typeof window === 'undefined') return
		this.#requested = true
		this.loading = true
		try {
			const rows = await listPresets('llm.icon_rules')
			const rules = rows.flatMap((row) => parseIconRules(row.body))
			this.rules = rules
		} catch {
			// 预设不可用（未登录/旧后端）时保持内置默认。
			this.rules = []
		} finally {
			this.loading = false
		}
	}
}

export const iconRulesState = new IconRulesState()
