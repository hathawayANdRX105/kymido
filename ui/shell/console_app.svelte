<script lang="ts">
	// 控制台外壳：选中的导航与路由/错误表面。
	// 页面清单来自产品的 `$app-nav`，外壳不认识具体页面。
	// 本地单用户模式：登录/账号体系不在本项目中（TODO: 公开版接入认证）。
	import { onMount, untrack } from 'svelte'
	import ConsoleShell from '$shell/console_shell.svelte'
	import { router } from '$router/router.svelte.js'
	import { domainDefaultHash, resolveHash } from '$router/nav.js'
	import { navDomains, navDomainsForRole, loadNavData } from '$app-nav'
	import faviconUrl from '$ui/icon/cat/favicon.svg?url&no-inline'
	import { harnessStatus } from '$api'
	import {
		Forbidden,
		InternalServerError,
		NotFound,
		Unauthorized,
		UnderMaintenance,
	} from '$kit/error/index.js'

	let { devOffline = false }: { devOffline?: boolean } = $props()
	const user = { role: 100 }
	let harnessEnabled = $state(false)
	const allDomains = $derived(navDomains(harnessEnabled))
	const domains = $derived(navDomainsForRole(user.role, harnessEnabled))
	const deniedRoute = $derived(router.errorStatus === 'not_found'
		&& resolveHash(allDomains, router.requestedHash) !== null)

	async function refreshHarnessCapability(): Promise<void> {
		if (devOffline) {
			harnessEnabled = true
			return
		}
		harnessEnabled = await harnessStatus()
			.then((status) => status.enabled)
			.catch(() => false)
	}

	function onLogout(): void {}

	function go(id: string) {
		window.location.hash = `#${id}`
	}

	function goHome(): void {
		router.errorStatus = null
		go(domainDefaultHash(domains, 0))
	}

	$effect(() => router.start(domains, (hash) => untrack(() => protectRoute(hash))))

	function protectRoute(requested: string): void {
		// 没有登录页：未知路由交给 router 的 not_found 表面。
		if (resolveHash(allDomains, requested)) return
	}

	onMount(() => {
		void Promise.all([refreshHarnessCapability(), loadNavData()])
	})
</script>

<svelte:head>
	<link rel="icon" type="image/svg+xml" href={faviconUrl} />
</svelte:head>

{#if deniedRoute || router.errorStatus === 'forbidden'}
	<Forbidden onHome={goHome} />
{:else if router.errorStatus === 'unauthorized'}
	<Unauthorized onHome={goHome} />
{:else if router.errorStatus === 'not_found'}
	<NotFound onHome={goHome} />
{:else if router.errorStatus === 'internal_server_error'}
	<InternalServerError onHome={goHome} />
{:else if router.errorStatus === 'under_maintenance'}
	<UnderMaintenance onHome={goHome} />
{:else}
	<ConsoleShell {domains} {onLogout} user={null} />
{/if}
