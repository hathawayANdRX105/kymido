<script lang="ts">
	// 历史条目全文的加载态容器：加载中转圈，失败可点重试，成功渲染 children。
	import type { Snippet } from 'svelte'
	import { t } from '$i18n/index.svelte.js'
	import { Spinner } from '$ui/icon/animated/spinner/index.js'

	let {
		loading,
		failed,
		onretry,
		children,
	}: {
		loading: boolean
		failed: boolean
		onretry: () => void
		children: Snippet
	} = $props()
</script>

{#if loading}
	<div class="flex items-center gap-1.5 text-xs text-muted-foreground">
		<Spinner size={12} class="animate-spin" />
		<span>{t('kit.chat.detail_loading')}</span>
	</div>
{:else if failed}
	<button type="button" class="text-left text-xs text-destructive" onclick={onretry}>
		{t('kit.chat.detail_failed')}
	</button>
{:else}
	{@render children()}
{/if}
