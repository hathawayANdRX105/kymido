<script lang="ts">
	// 输入区：排队消息列表、错误提示、输入框与模型菜单；目录/上下文入口已上移到页头。
	// 输入框本身是无业务语义的 kit 组件，这里只负责页面级组合。
	import { Icon } from '$ui/icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { ChatComposer } from '$kit/chat-composer/index.js'
	import { t } from '$i18n/index.svelte.js'
	import ModelCombo from './model_combo.svelte'
	import type { Snippet } from 'svelte'

	let {
		running,
		error,
		onsubmit,
		oncancel,
		queued = [],
		onRemoveQueued = null,
		anchor,
	}: {
		running: boolean
		error: string | null
		onsubmit: (text: string) => void
		oncancel: () => void
		queued?: string[]
		onRemoveQueued?: ((index: number) => void) | null
		/** 输入框上方的悬浮内容（如回到底部锚点）。 */
		anchor?: Snippet
	} = $props()

</script>

<div class="mx-auto w-full max-w-3xl">
	{#if error}
		<div
			class="pointer-events-auto mb-2 flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
			role="alert"
		>
			<Icon name="alert-circle" size={14} class="mt-0.5 shrink-0" />
			<span class="min-w-0 break-words">{error}</span>
		</div>
	{/if}
	{#if queued.length > 0}
		<div class="pointer-events-auto mb-1.5 flex max-h-28 flex-col gap-1 overflow-y-auto">
			{#each queued as item, i (i)}
				<div
					class="flex items-center gap-2 rounded-lg border border-border/50 bg-muted/25 px-2 py-1 text-[0.68rem] text-muted-foreground"
				>
					<span class="font-mono text-[0.6rem] text-muted-foreground/50">{i + 1}</span>
					<span class="min-w-0 flex-1 truncate">{item}</span>
					<IconButton
						size="sm"
						class="shrink-0 text-muted-foreground/60 hover:bg-accent hover:text-foreground"
						onclick={() => onRemoveQueued?.(i)}
						aria-label={t('common.delete')}
						title={t('common.delete')}
					>
						<Icon name="x" size={12} />
					</IconButton>
				</div>
			{/each}
		</div>
	{/if}
	{#if anchor}
		<div class="relative mb-1.5 flex justify-center">
			<div class="pointer-events-auto">{@render anchor()}</div>
		</div>
	{/if}
	<ChatComposer {running} {onsubmit} {oncancel}>
		{#snippet toolbar()}
			<ModelCombo />
		{/snippet}
	</ChatComposer>
	<!-- 抽屉贴底后给输入区与屏幕下缘留 8px 呼吸缝。 -->
	<div class="h-2 shrink-0" aria-hidden="true"></div>
</div>
