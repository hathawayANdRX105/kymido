// Harness 导航域：聊天页与自定义会话树侧栏。
import type { NavDomain } from '$router/nav.js'
import { pageItems } from '$router/nav_pages.js'

export function harnessDomain(): NavDomain {
	return {
		id: 'harness',
		labelKey: 'relay.nav.group.harness',
		icon: 'cat-harness',
		sections: [
			{
				id: 'harness',
				labelKey: 'relay.nav.section.harness',
				items: [pageItems.harnessChat],
			},
		],
		defaultItem: null,
		dockPlacement: 'center',
		sidebar: () => import('./sidebar.svelte'),
	}
}
