<script lang="ts">
	// 控制台外壳：选中的导航与路由/错误表面。
	// 页面清单来自产品的 `$app-nav`，外壳不认识具体页面。
	// 本地单用户模式：登录/账号体系不在本项目中（TODO: 公开版接入认证）。
	import { onMount } from 'svelte'
	import ConsoleShell from '$shell/console_shell.svelte'
	import { router } from '$router/router.svelte.js'
	import { domainDefaultHash } from '$router/nav.js'
	import { navDomainsForRole, loadNavData } from '$app-nav'
	import faviconUrl from '$ui/icon/cat/favicon.svg?url&no-inline'
	import { harnessStatus } from '$api'
	import { ErrorPage } from '$kit/error/index.js'

	let { devOffline = false }: { devOffline?: boolean } = $props()
	const user = { role: 100 }
	let harnessEnabled = $state(false)
	// harness 能力还没问回来时不算「没有域」，避免首屏闪 503 空态。
	let harnessChecked = $state(false)
	const domains = $derived(navDomainsForRole(user.role, harnessEnabled))

	async function refreshHarnessCapability(): Promise<void> {
		if (devOffline) {
			harnessEnabled = true
			harnessChecked = true
			return
		}
		harnessEnabled = await harnessStatus()
			.then((status) => status.enabled)
			.catch(() => false)
		harnessChecked = true
	}

	function go(id: string) {
		window.location.hash = `#${id}`
	}

	function goHome(): void {
		router.errorStatus = null
		const home = domainDefaultHash(domains, 0)
		if (home) go(home)
	}

	// 能力未探测完时不分支到任何表面：旧版首屏总有 insights 域，现在初始
	// domains 为空，让 router 先同步会把未知 hash 暂存成 not_found 闪 404。
	$effect(() => {
		if (!harnessChecked) return
		return router.start(domains)
	})

	onMount(() => {
		void Promise.all([refreshHarnessCapability(), loadNavData()])
	})
</script>

<svelte:head>
	<link rel="icon" type="image/svg+xml" href={faviconUrl} />
</svelte:head>

{#if !harnessChecked}
	<!-- harness 能力探测中：不渲染任何表面，避免 404/503 闪屏。 -->
	<div class="min-h-dvh"></div>
{:else if domains.length === 0}
	<!-- 探测完成后仍没有任何可用域（harness 后端关闭）：无页可渲染，落到 503 空态。 -->
	<ErrorPage status="under_maintenance" onHome={goHome} />
{:else if router.errorStatus}
	<ErrorPage status={router.errorStatus} onHome={goHome} />
{:else}
	<ConsoleShell {domains} />
{/if}
