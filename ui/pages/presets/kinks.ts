// 预设种类注册表：每个种类只声明格式、套用方式、文案与导航图标。
// 新增一种预设时在这里加一条即可，抽屉的种类 tab 与文案从这里派生。
import type { PresetFormat } from '$api'
import type { NavigationIconName } from '$ui/icon/catalog.js'

export type PresetApply = 'replace' | 'merge' | 'load'

export interface PresetKind {
	kind: string
	format: PresetFormat
	apply: PresetApply
	labelKey: string
	icon: NavigationIconName
}

export const PRESET_KINDS: readonly PresetKind[] = [
	{
		kind: 'channels.headers',
		format: 'headers',
		apply: 'merge',
		labelKey: 'relay.presets.kind.headers',
		icon: 'server',
	},
	{
		kind: 'channels.probe_prompt',
		format: 'text',
		apply: 'replace',
		labelKey: 'relay.presets.kind.probe_prompt',
		icon: 'shield',
	},
	{
		kind: 'harness.model_config',
		format: 'options',
		apply: 'load',
		labelKey: 'relay.presets.kind.model_config',
		icon: 'messages-square',
	},
]

export function presetKind(kind: string): PresetKind | undefined {
	return PRESET_KINDS.find((entry) => entry.kind === kind)
}
