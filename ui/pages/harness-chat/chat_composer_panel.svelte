<script lang="ts">
	// 输入区：错误提示、输入框、模型菜单与配置入口。
	// 输入框本身是无业务语义的 kit 组件，这里只负责页面级组合。
	import { Icon, NavigationIcon } from '$ui/icon/index.js'
	import { Button } from '$kit/button/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { ChatComposer } from '$kit/chat-composer/index.js'
	import * as Popover from '$kit/popover/index.js'
	import { t } from '$i18n/index.svelte.js'
	import ContextMeter from './context_meter.svelte'
	import DirPicker from './dir_picker.svelte'
	import ModelCombo from './model_combo.svelte'
	import { compactUnit, formatCompact } from '$helper/format.js'
	import type { ContextUsage } from './view_model.js'
	import type { Snippet } from 'svelte'
	import { navMenu } from '$shell/nav_menu.svelte.js'

	let {
		running,
		error,
		cwdLabel = '',
		cwdTitle = '',
		onPickDir = null,
		onsubmit,
		oncancel,
		contextUsage = { inputTokens: 0, outputTokens: 0, reasoningTokens: 0 },
		contextMax = 0,
		avgTps = 0,
		queued = [],
		onRemoveQueued = null,
		anchor,
	}: {
		running: boolean
		error: string | null
		cwdLabel?: string
		cwdTitle?: string
		onPickDir?: ((path: string) => void) | null
		onsubmit: (text: string) => void
		oncancel: () => void
		contextUsage?: ContextUsage
		contextMax?: number
		avgTps?: number
		queued?: string[]
		onRemoveQueued?: ((index: number) => void) | null
		/** 输入框上方的悬浮内容（如回到底部锚点）。 */
		anchor?: Snippet
	} = $props()

	/** 数值按量纲换色：k 灰、m 蓝、b 绿、t 橙。 */
	function unitClass(value: number): string {
		switch (compactUnit(value)) {
			case 'k':
				return 'text-muted-foreground'
			case 'm':
				return 'text-accent-blue'
			case 'b':
				return 'text-success'
			case 't':
				return 'text-latency-orange'
			default:
				return 'text-foreground/80'
		}
	}

	let dirOpen = $state(false)
</script>

<div class="mx-auto w-full max-w-3xl">
	{#if error}
		<div
			class="mb-2 flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
			role="alert"
		>
			<Icon name="alert-circle" size={14} class="mt-0.5 shrink-0" />
			<span class="min-w-0 break-words">{error}</span>
		</div>
	{/if}
	{#if queued.length > 0}
		<div class="mb-1.5 flex max-h-28 flex-col gap-1 overflow-y-auto">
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
	<div class="mb-1.5 grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-2">
		<button
			type="button"
			class="nav-menu-trigger"
			onclick={() => navMenu.show()}
			aria-label={t('relay.nav.group.settings')}
		>
			<NavigationIcon name="layout-grid" size={15} />
		</button>
		{#if anchor}
			<div class="flex min-w-0 justify-center">{@render anchor()}</div>
		{/if}
	</div>
	<ChatComposer {running} {onsubmit} {oncancel}>
		{#snippet toolbar()}
			<ModelCombo />
		{/snippet}
	</ChatComposer>
	<div
		class="mt-1 grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-2 px-1.5"
	>
		<Popover.Root bind:open={dirOpen}>
			<Popover.Trigger>
				{#snippet child({ props })}
					<Button
						{...props}
						variant="ghost"
						size="sm"
						class="h-6 max-w-[10rem] min-w-0 justify-self-start gap-1.5 rounded-full border border-transparent px-2 text-xs font-normal text-muted-foreground hover:border-border/60 hover:bg-muted/30 hover:text-foreground"
						title={cwdTitle || cwdLabel}
						data-testid="harness-composer-dir-btn"
					>
						<Icon name="folder" size={13} class="shrink-0" />
						<span class="truncate">{cwdLabel || '~'}</span>
					</Button>
				{/snippet}
			</Popover.Trigger>
			<DirPicker bind:open={dirOpen} initialPath={cwdTitle} onConfirm={(path) => onPickDir?.(path)} />
		</Popover.Root>
		<div
			class="col-start-2 hidden min-w-0 items-center justify-center justify-self-center gap-1.5 font-mono text-[0.62rem] tabular-nums text-muted-foreground/60 md:flex"
		>
			<span><span class={unitClass(avgTps)}>{avgTps >= 1000 ? formatCompact(avgTps) : avgTps.toFixed(1)}</span> t/s</span>
			<span class="text-muted-foreground/30">·</span>
			<span><span class={unitClass(contextUsage.inputTokens)}>{formatCompact(contextUsage.inputTokens)}</span> in</span>
			<span class="text-muted-foreground/30">·</span>
			<span><span class={unitClass(contextUsage.outputTokens)}>{formatCompact(contextUsage.outputTokens)}</span> out</span>
		</div>
		<div class="col-start-3 justify-self-end">
			<ContextMeter usage={contextUsage} maxTokens={contextMax} />
		</div>
	</div>
</div>

<style>
	.nav-menu-trigger {
		display: inline-flex;
		height: 1.75rem;
		width: 1.75rem;
		align-items: center;
		justify-content: center;
		border: 1px solid var(--border);
		border-radius: 999px;
		/* 底部栏透明，按钮自带与输入区一致的表面，避免背景透出来。 */
		background-color: color-mix(in oklch, var(--card) 80%, transparent);
		backdrop-filter: blur(16px);
		color: var(--muted-foreground);
	}
	.nav-menu-trigger:hover {
		background-color: var(--muted);
		color: var(--foreground);
	}
</style>
