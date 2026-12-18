// 预设导航域：icon rail 上的一格，条目按预设种类从注册表派生。
import type { NavDomain, NavItem } from '$router/nav.js'
import { PRESET_KINDS } from './kinks.js'
import PresetsSkeleton from './presets_skeleton.svelte'

export function presetsDomain(): NavDomain {
	const items: NavItem[] = PRESET_KINDS.map((kind) => ({
		id: `presets:${kind.kind}`,
		labelKey: kind.labelKey,
		icon: kind.icon,
		page: () => import('./index.svelte'),
		skeleton: PresetsSkeleton,
		requiresAdmin: true,
	}))
	return {
		id: 'presets',
		labelKey: 'relay.nav.group.presets',
		icon: 'cat-settings',
		sections: [
			{
				id: 'presets',
				labelKey: 'relay.nav.section.presets',
				items,
			},
		],
		defaultItem: null,
		searchable: false,
	}
}
