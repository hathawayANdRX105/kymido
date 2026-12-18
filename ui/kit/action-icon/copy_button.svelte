<script lang="ts">
	// CopyButton —— 复制动作的三态按钮：copy → 转圈 → check。
	//
	// `text` 为空时是纯图标按钮；给出 `text` 时图标长在文本右侧，
	// 三个阶段都保留文本，只替换图标（用于密钥那类「文本 + 图标同一按钮」）。
	import ActionIcon from './action_icon.svelte'
	import ActionGlyph from './action_glyph.svelte'
	import { cn } from '$helper/utils.js'
	import { Spinner } from '$ui/icon/animated/spinner/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { ButtonSize, ButtonVariant } from '$kit/button/index.js'

	let {
		oncopy,
		text,
		iconSize = 14,
		class: className,
		label,
		disabled = false,
		copiedLabel,
		variant = 'ghost',
		size = 'default' as ButtonSize,
		holdMs = 1600,
		loadingMs = 220,
		onsuccess,
		...rest
	}: {
		/// 实际写入动作。
		oncopy: () => Promise<void> | void
		/// 显示在图标左侧的文本（如密钥预览）。
		text?: string
		/// 图标边长（像素）。
		iconSize?: number
		class?: string
		/// 外部禁用；加载态另有内建禁用。
		disabled?: boolean
		label?: string
		copiedLabel?: string
		/// 按钮外观，直接沿用 kit Button 的变体表。
		variant?: ButtonVariant
		/// 按钮尺寸档位，直接沿用 kit Button 的尺寸表。
		size?: ButtonSize
		holdMs?: number
		loadingMs?: number
		/// 复制成功后的回调（如整行变色）。
		onsuccess?: () => void
		/// 透传到 <button> 的其余属性（如 data-testid、aria-expanded）。
		[key: `data-${string}`]: string | undefined
	} = $props()

	const idleLabel = $derived(label ?? t('kit.action.copy'))
	const doneLabel = $derived(copiedLabel ?? t('kit.action.copied'))
</script>

<ActionIcon
	{disabled}
	{variant}
	{size}
	action={oncopy}
	{loadingMs}
	{holdMs}
	onseffect={(phase) => {
		if (phase === 'success') onsuccess?.()
	}}
	class={cn('gap-1.5', className)}
	ariaLabel={idleLabel}
	successLabel={doneLabel}
	{...rest}
>
	{#snippet idle()}
		{#if text}<span class="truncate">{text}</span>{/if}
		<ActionGlyph name="copy" size={iconSize} />
	{/snippet}
	{#snippet loading()}
		{#if text}<span class="truncate">{text}</span>{/if}
		<Spinner size={iconSize} class="animate-spin" />
	{/snippet}
	{#snippet success()}
		{#if text}<span class="truncate">{text}</span>{/if}
		<ActionGlyph name="check" size={iconSize} />
	{/snippet}
	{#snippet error()}
		{#if text}<span class="truncate">{text}</span>{/if}
		<ActionGlyph name="copy" size={iconSize} class="text-destructive" />
	{/snippet}
</ActionIcon>