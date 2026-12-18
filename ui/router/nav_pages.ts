// 控制台页面目录：页面 id、文案、图标、懒加载与最小可见性。
//
// 这里是共享的页面事实，不是产品导航。产品 app 从 `pageItems` 选页面并按
// 自己的域/分区组装；role 过滤由 `filterNavDomainsForRole` 统一处理。
import type { NavItem } from '$router/nav.js'
import OverviewSkeleton from '$ui/pages/overview/overview_skeleton.svelte'
import HarnessChatSkeleton from '$ui/pages/harness-chat/harness_chat_skeleton.svelte'
import AliasesSkeleton from '$ui/pages/relay-aliases/aliases_skeleton.svelte'
import ChannelsSkeleton from '$ui/pages/relay-channels/channels_skeleton.svelte'
import StatsSkeleton from '$ui/pages/relay-stats/stats_skeleton.svelte'

export const pageItems = {
	overview: {
		id: 'overview',
		labelKey: 'relay.nav.item.overview',
		icon: 'layout-grid',
		page: () => import('$ui/pages/overview/index.svelte'),
		skeleton: OverviewSkeleton,
		requiresAdmin: true,
	},
	harnessChat: {
		id: 'harness-chat',
		labelKey: 'relay.nav.item.harness_chat',
		icon: 'sparkles',
		page: () => import('$ui/pages/harness-chat/index.svelte'),
		skeleton: HarnessChatSkeleton,
		requiresAdmin: true,
	},
	aliases: {
		id: 'aliases',
		labelKey: 'relay.nav.item.aliases',
		icon: 'signpost',
		page: () => import('$ui/pages/relay-aliases/index.svelte'),
		skeleton: AliasesSkeleton,
		requiresAdmin: true,
	},
	channels: {
		id: 'channels',
		labelKey: 'relay.nav.item.channels',
		icon: 'network',
		page: () => import('$ui/pages/relay-channels/index.svelte'),
		skeleton: ChannelsSkeleton,
		requiresAdmin: true,
	},
	stats: {
		id: 'stats',
		labelKey: 'relay.nav.item.stats',
		icon: 'chart-bar',
		page: () => import('$ui/pages/relay-stats/index.svelte'),
		skeleton: StatsSkeleton,
		requiresAdmin: true,
	},
} satisfies Record<string, NavItem>
