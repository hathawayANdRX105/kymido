// 图标族统一入口：普通字形与 LLM 标记的公共出口。
// 猫形与动图各有独立入口（./cat/index.js、./animated/index.js），
// 避免普通图标消费方连带打包猫形与转圈等动图。
export { GlyphSlot, Icon, ActionIcon, DataIcon, NavigationIcon } from './common/index.js'
export { LlmIcon, modelIcon } from './llm/index.js'
export { default as ChannelIcon } from './channel/channel_icon.svelte'
export {
	channelIconFor,
	channelIconPresets,
	channelIdForIcon,
	resolveChannelPreset,
} from './channel/channel_icons.js'
export type { ChannelIconPreset } from './channel/channel_icons.js'
export { default as DomainIcon } from './domain_icon.svelte'
export {
	ICON_CATALOG,
	ICON_CATEGORIES,
	ICON_GROUPS,
	ICON_NAMES,
	NO_LOGO,
	filterIconCatalog,
	parseLlmIconName,
} from './catalog.js'
export type {
	ActionIconName,
	DataIconName,
	IconCatalogEntry,
	IconCategory,
	IconFilterCategory,
	IconName,
	IconSelection,
	LlmIconName,
	NavigationIconName,
} from './catalog.js'
export type { ModelMarkName, VendorName } from './llm/registry.js'
