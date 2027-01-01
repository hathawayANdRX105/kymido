<script lang="ts">
	// DetailPane：右侧 detail 面的外框（记录视图本体）。
	// 桌面与移动共用：桌面由 pane-track 从右侧滑入顶替 main pane，
	// 移动端是 MobileStage 轨道上的第三面。外壳只负责摆位置，不画接缝。
	// 记录正文由页面通过 `detail.view.content` 提供。
	//
	// 移动端头部是悬浮在滚动正文之上的覆盖层：随滚动淡出，正文以实测高度
	// 预留初始空间；桌面头部仍在文档流内固定显示。
	import { t } from '$i18n/index.svelte.js'
	import { Icon } from '$ui/icon/index.js'
	import { CopyButton } from '$kit/action-icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { Button } from '$kit/button/index.js'
	import { ScrollSectionNavigation } from '$kit/scroll-section-navigation/index.js'
	import * as Empty from '$kit/empty/index.js'
	import { cn } from '$helper/utils.js'
	import { useDetail } from './detail.svelte.js'
	import { scrollPresence } from '$helper/scroll_intent.svelte.js'
	import { animatePageBlocks } from './page_block_entrance.js'

	let { class: className, mobile = false }: { class?: string; mobile?: boolean } = $props()

	const detail = useDetail()
	const view = $derived(detail.view)
	// 移动端头部是悬浮层：跟随详情面板自己的滚动意图（与主面板同理，到顶/到底/向上滚时显示），
	// 桌面头部在文档流内恒显示。
	const headerVisible = $derived(!mobile || detail.intent.chromeVisible)
	const headerPresence = scrollPresence(() => headerVisible)
	/** 移动端实测头部高度：头部已脱流，正文靠它预留初始空间、分节图靠它避让。 */
	let headerHeight = $state(0)
	// 桌面头部仍占文档流，分节图保持默认偏移；移动端加上实测头部高度避让。
	const sectionMapOffset = $derived(16 + (mobile ? headerHeight : 0))

	// 打开或切换记录时，正文卡片沿用页面入场动效，而不是瞬间替换。
	// 动效由共享 helper 负责清理，记录变化时重放。
	$effect(() => {
		void view?.id
		if (!detail.viewport) return
		detail.intent.reset(detail.viewport.scrollTop)
		return animatePageBlocks(detail.viewport, {
			reducedMotion: window.matchMedia('(prefers-reduced-motion: reduce)').matches,
		})
	})
</script>

<svelte:window onkeydown={(event) => {
	if (event.key === 'Escape' && detail.open && !event.defaultPrevented) detail.close()
}} />

<aside data-slot="detail-pane" class={cn('detail-pane', mobile && 'detail-pane--mobile', className)}>
	<header
		class={cn('detail-pane-header', view?.header && 'detail-pane-header--custom')}
		bind:offsetHeight={headerHeight}
		style:opacity={mobile ? headerPresence.current : undefined}
		inert={!headerVisible || undefined}
		aria-hidden={!headerVisible || undefined}
	>
		<div class="min-w-0 flex-1">
			{#if view?.header}
				{@render view.header()}
			{:else}
				<h2 class="truncate text-base font-medium">
					{view ? view.title : t('detail.empty_title')}
				</h2>
				{#if view?.subtitle}
					<p class="truncate text-muted-foreground text-xs">{view.subtitle}</p>
				{/if}
			{/if}
		</div>
		<div class="flex flex-none items-center gap-0.5">
			{#if view?.copyText}
				<CopyButton
					oncopy={() => navigator.clipboard.writeText(view?.copyText ?? '')}
					size="icon-sm"
					iconSize={16}
					label={t('detail.copy')}
					data-testid="detail-copy"
				/>
			{/if}
			{#each view?.actions ?? [] as action (action.id)}
				<IconButton
					size="sm"
					disabled={action.disabled}
					onclick={() => action.onSelect()}
					aria-label={action.label}
					title={action.label}
					data-testid="detail-action"
				>
					<Icon name={action.icon} size={16} />
				</IconButton>
			{/each}
			{#if view?.sectionNavigation}
				<ScrollSectionNavigation placement="map" viewport={detail.viewport} offset={sectionMapOffset} enabled={detail.open} />
			{/if}
			{#if view?.closeLabel}
				<Button variant="outline" size="sm" onclick={() => detail.close()} title={view.closeLabel} aria-label={view.closeLabel} data-testid="detail-close">
					<Icon name="arrow-left" size={14} />
					<span class="hidden sm:inline">{view.closeLabel}</span>
					<span class="sr-only sm:hidden">{view.closeLabel}</span>
				</Button>
			{:else}
				<IconButton
					size="sm"
					onclick={() => detail.close()}
					aria-label={t('detail.close')}
					title={t('detail.close')}
					data-testid="detail-close"
				>
					<Icon name="x" size={16} />
				</IconButton>
			{/if}
		</div>
	</header>

	<div class="detail-pane-scroll-host">
		<div
			class={cn('detail-pane-body min-w-0', view?.flushBody && 'detail-pane-body--flush')}
			style:--detail-top={mobile ? `${headerHeight}px` : undefined}
			data-testid="detail-body"
			{@attach detail.attachViewport}
		>
			{#if view}
				{@const body = view.content}
				{@render body()}
			{:else}
				<Empty.Root class="h-full border-0">
					<Empty.Header>
						<Empty.Media variant="icon">
							<Icon name="panel-right" size={26} />
						</Empty.Media>
						<Empty.Title class="text-sm">{t('detail.empty_title')}</Empty.Title>
						<Empty.Description class="text-xs">{t('detail.empty_hint')}</Empty.Description>
					</Empty.Header>
				</Empty.Root>
			{/if}
		</div>
	</div>
</aside>

<style>
	.detail-pane {
		display: flex;
		min-height: 0;
		height: 100%;
		flex-direction: column;
		overflow: hidden;
		position: relative;
		isolation: isolate;
		/* 接缝由舞台绘制，这里只铺底色。 */
		background-color: var(--background);
		color: var(--foreground);
	}
	.detail-pane-header {
		display: flex;
		flex: none;
		align-items: center;
		gap: 0.5rem;
		height: calc(var(--header-height) + 1rem);
		padding: 0.5rem 0.75rem;
		border-bottom: 1px solid var(--border);
	}
	.detail-pane-header--custom {
		height: auto;
		align-items: flex-start;
		padding: 0.5rem;
	}
	.detail-pane-body {
		min-height: 0;
		flex: 1 1 0%;
		overflow-y: auto;
		overflow-x: hidden;
		padding: 1rem;
		font-size: var(--text-sm);
	}
	.detail-pane-scroll-host {
		position: relative;
		min-height: 0;
		flex: 1 1 0%;
	}
	.detail-pane-scroll-host > .detail-pane-body {
		height: 100%;
	}
	.detail-pane-body--flush {
		padding: 0 0 calc(4.5rem + env(safe-area-inset-bottom));
	}
	/* 移动端：头部脱流悬浮在滚动正文之上，淡出时让出整条区域，
	 * 不留 64px 空带；高 z-index 让标题盖在滚动内容之上，底板是下面的渐变带。 */
	.detail-pane--mobile .detail-pane-header {
		position: absolute;
		inset-inline: 0;
		top: 0;
		z-index: 20;
		/* 与主面板顶栏同一套外观：一条贴着标题的渐隐带，没有下边界线，
		   越往下越透，绝不出现一块实心板。 */
		background-color: transparent;
		background-image: linear-gradient(
			to bottom,
			color-mix(in srgb, var(--background) 96%, transparent) 0%,
			color-mix(in srgb, var(--background) 76%, transparent) 44%,
			transparent 82%
		);
		border-bottom: 0;
		pointer-events: none;
	}
	.detail-pane--mobile .detail-pane-header > :global(*) {
		pointer-events: auto;
	}
	/* 正文用实测头部高度预留初始空间；--flush 的 0 上边距保持不变。 */
	.detail-pane--mobile .detail-pane-body {
		padding-top: calc(var(--detail-top, 0px) + 1rem);
	}
	.detail-pane--mobile .detail-pane-body--flush {
		padding-top: var(--detail-top, 0px);
	}
</style>
