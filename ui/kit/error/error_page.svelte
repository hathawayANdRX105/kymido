<script lang="ts" module>
	export type ErrorPageProps = {
		/** 由包装页面注入：401/403/404/500/503。 */
		status: import('./status.js').ErrorStatus
		/** 16:9 图片；默认使用 shadcn 占位图（默认图会加
 * 暗色预设滤镜，自定义图片则不加）。 */
		backgroundImage?: string
		/** 覆盖 i18n 标题/提示。 */
		title?: string
		hint?: string
		/** 首页按钮文案；`onHome` 为 undefined 时不渲染该按钮
 * （静态页面）。 */
		homeLabel?: string
		onHome?: () => void
		/** 仅在真实链接时渲染“联系我们”——绝不要传 `#` 或空
 * 字符串。 */
		contactHref?: string
	}
</script>

<script lang="ts">
	// ErrorPage — 共享的 401 / 403 / 404 / 500 / 503 页面（移植自
	// ui/kit/src/error/error_page.rs，后者源自 shadcn dashboard landing
	// 模板）。
	//
	// 布局：整屏居中列——16:9 占位图，随后代码、标题、提示与操作按钮纵向
	// 居中堆叠。各错误码的包装组件只携带自身状态；布局与文案回退都在这里。
	// 该页无状态，全部 props 由调用方注入，文案缺省走 i18n。
	import { t } from '$i18n/index.svelte.js'
	import { Button } from '$kit/button/index.js'
	import {
		DEFAULT_ERROR_BACKGROUND,
		ERROR_STATUS_CODE,
		errorHintKey,
		errorTitleKey,
	} from './status.js'

	let {
		status,
		backgroundImage = DEFAULT_ERROR_BACKGROUND,
		title,
		hint,
		homeLabel = t('not_found.home'),
		onHome,
		contactHref,
	}: ErrorPageProps = $props()

	const code = $derived(ERROR_STATUS_CODE[status])
	const resolvedTitle = $derived(title ?? t(errorTitleKey(status)))
	const resolvedHint = $derived(hint ?? t(errorHintKey(status)))
	const imgClass = $derived(
		backgroundImage === DEFAULT_ERROR_BACKGROUND
			? 'error-page-img--default w-full h-auto rounded-xl object-cover aspect-video'
			: 'w-full h-auto rounded-xl object-cover aspect-video',
	)
</script>

<main
	data-testid="error-page"
	data-error-code={code}
	aria-label={resolvedTitle}
	class="mx-auto flex min-h-dvh w-full flex-col items-center justify-center gap-8 p-8 md:gap-12 md:p-16"
>
	<div class="relative w-full max-w-[960px] shrink-0">
		<img src={backgroundImage} alt="" class={imgClass} loading="eager" width="960" height="540" />
	</div>
	<div class="text-center">
		<h1 class="mb-4 text-3xl font-bold">{code}</h1>
		<h2 class="mb-3 text-2xl font-semibold">{resolvedTitle}</h2>
		<p class="text-base">{resolvedHint}</p>
		<div class="mt-6 flex items-center justify-center gap-4 md:mt-8">
			{#if onHome}
				<Button data-testid="error-page-home" onclick={onHome}>{homeLabel}</Button>
			{/if}
			{#if contactHref}
				<Button
					variant="outline"
					data-testid="error-page-contact"
					href={contactHref}
				>
					{t('error.contact_us')}
				</Button>
			{/if}
		</div>
	</div>
</main>

<style>
	/* 暗色预设下对默认占位图做滤镜；自定义图片保持原样
	 * （与 Rust 侧相同的契约：本站仅暗色，主题由 data-theme 驱动，
	 * 而非 .dark 类）。 */
	:global(:root:not([data-theme='light'])) .error-page-img--default {
		filter: brightness(0.95) invert(1);
	}
</style>
