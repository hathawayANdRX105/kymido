<script lang="ts" module>
	export type ErrorPageProps = {
		/** 由入口注入：401/403/404/500/503。 */
		status: import('./status.js').ErrorStatus
		/** 覆盖 i18n 标题/提示。 */
		title?: string
		hint?: string
		/** 首页按钮文案；`onHome` 为 undefined 时不渲染该按钮。 */
		homeLabel?: string
		onHome?: () => void
	}
</script>

<script lang="ts">
	// ErrorPage — 共享的 401 / 403 / 404 / 500 / 503 页面。
	// 布局：整屏居中的一张紧凑卡片——状态码、标题、提示与返回按钮；
	// 各状态码由入口直接传 status，不再为每个码留一层包装组件。
	// 该页无状态，全部 props 由调用方注入，文案缺省走 i18n。
	import { t } from '$i18n/index.svelte.js'
	import { Button } from '$kit/button/index.js'
	import { ERROR_STATUS_CODE, errorHintKey, errorTitleKey } from './status.js'

	let {
		status,
		title,
		hint,
		homeLabel = t('not_found.home'),
		onHome,
	}: ErrorPageProps = $props()

	const code = $derived(ERROR_STATUS_CODE[status])
	const resolvedTitle = $derived(title ?? t(errorTitleKey(status)))
	const resolvedHint = $derived(hint ?? t(errorHintKey(status)))
</script>

<main
	data-testid="error-page"
	data-error-code={code}
	aria-label={resolvedTitle}
	class="flex min-h-dvh w-full flex-col items-center justify-center p-6"
>
	<div class="w-full max-w-sm rounded-xl border border-border bg-card px-6 py-8 text-center">
		<p class="font-mono text-xs tracking-widest text-muted-foreground">{code}</p>
		<h1 class="mt-2 text-xl font-semibold">{resolvedTitle}</h1>
		<p class="mt-2 text-sm leading-relaxed text-muted-foreground">{resolvedHint}</p>
		{#if onHome}
			<Button class="mt-6" data-testid="error-page-home" onclick={onHome}>{homeLabel}</Button>
		{/if}
	</div>
</main>
