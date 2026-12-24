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
	const domains = $derived(navDomainsForRole(user.role, harnessEnabled))

	async function refreshHarnessCapability(): Promise<void> {
		if (devOffline) {
			harnessEnabled = true
			return
		}
		harnessEnabled = await harnessStatus()
			.then((status) => status.enabled)
			.catch(() => false)
	}

	function go(id: string) {
		window.location.hash = `#${id}`
	}

	function goHome(): void {
		router.errorStatus = null
		go(domainDefaultHash(domains, 0))
	}

	$effect(() => router.start(domains))

	onMount(() => {
		void Promise.all([refreshHarnessCapability(), loadNavData()])
	})
</script>

<svelte:head>
	<link rel="icon" type="image/svg+xml" href={faviconUrl} />
</svelte:head>

{#if router.errorStatus}
	<ErrorPage status={router.errorStatus} onHome={goHome} />
{:else}
	<ConsoleShell {domains} />
{/if}
