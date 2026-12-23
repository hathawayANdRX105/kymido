// 开发入口的全路由导航 spec。
//
// 这里只组装页面目录与共享页面域；role 过滤与 harness 侧栏都在
// `ui`，产品入口不接触具体 DTO 或权限规则。
import type { NavDomain } from '$router/nav.js'
import { filterNavDomainsForRole } from '$router/nav.js'
import { pageItems } from '$router/nav_pages.js'
import { harnessDomain } from '$ui/pages/harness-chat/nav.js'
import { presetsDomain } from '$ui/pages/presets/nav.js'

/** 拉取导航规格所需的后端数据。 */
export async function loadNavData(): Promise<void> {}

export function navDomains(harnessEnabled = true): NavDomain[] {
	// 第一个域即默认落地页：Harness chat 是主页，其余域按日常使用顺序排列。
	return [
		...(harnessEnabled ? [harnessDomain()] : []),
		{
			id: 'insights',
			labelKey: 'relay.nav.group.insights',
			icon: 'cat-relay',
			sections: [
				{
					id: 'overview',
					labelKey: 'relay.nav.section.overview',
					items: [pageItems.overview],
				},
			],
			defaultItem: null,
		},
		{
			id: 'admin',
			labelKey: 'relay.nav.group.admin',
			icon: 'cat-admin',
			sections: [
				{
					id: 'admin',
					labelKey: 'relay.nav.group.admin',
					items: [
						pageItems.aliases,
						pageItems.channels,
					],
				},
			],
			defaultItem: null,
		},
		presetsDomain(),
	]
}

export function navDomainsForRole(role: number, harnessEnabled = true): NavDomain[] {
	return filterNavDomainsForRole(navDomains(harnessEnabled), role)
}
