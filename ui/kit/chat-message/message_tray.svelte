<script lang="ts">
	// 消息底部动作托盘：桌面悬停/聚焦显形，移动端由消息面板点按展开。
	// 不画边框或背景，动作图标直接落在消息下方；分支版本翻页常显在最右侧。
	import { t } from '$i18n/index.svelte.js'
	import { cn } from '$helper/utils.js'
	import { Icon } from '$ui/icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import CopyButton from './copy_button.svelte'
	import type { ChatVersion } from './types.js'

	let {
		text,
		open = false,
		class: className,
		onedit,
		version,
		onversion,
	}: {
		text: string
		open?: boolean
		class?: string
		/** 编辑入口；不传则不显示。 */
		onedit?: () => void
		/** 分支版本；count > 1 时显示翻页。 */
		version?: ChatVersion
		onversion?: (direction: 'prev' | 'next') => void
	} = $props()
</script>

<div class={cn('flex items-center gap-1', className)}>
	<div
		class={cn(
			'flex items-center gap-1 transition-opacity',
			open ? 'opacity-100' : 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100',
		)}
	>
		<CopyButton {text} />
		{#if onedit}
			<IconButton
				size="sm"
				onclick={onedit}
				aria-label={t('kit.chat.edit')}
				title={t('kit.chat.edit')}
			>
				<Icon name="pen-line" size={13} />
			</IconButton>
		{/if}
	</div>
	{#if version && version.count > 1 && onversion}
		<div
			class="ml-0.5 flex items-center gap-0.5 text-muted-foreground"
			data-testid="chat-version-pager"
		>
			<IconButton
				size="sm"
				disabled={version.prevSeq == null}
				onclick={() => onversion('prev')}
				aria-label={t('kit.chat.previous_version')}
				title={t('kit.chat.previous_version')}
			>
				<Icon name="chevron-right" size={13} class="rotate-180" />
			</IconButton>
			<span class="min-w-7 text-center text-[11px] tabular-nums">
				{version.index + 1}/{version.count}
			</span>
			<IconButton
				size="sm"
				disabled={version.nextSeq == null}
				onclick={() => onversion('next')}
				aria-label={t('kit.chat.next_version')}
				title={t('kit.chat.next_version')}
			>
				<Icon name="chevron-right" size={13} />
			</IconButton>
		</div>
	{/if}
</div>
