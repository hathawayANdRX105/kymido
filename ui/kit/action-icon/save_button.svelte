<script lang="ts">
	// SaveButton —— 保存动作的三态按钮：文本 → 转圈 → check。
	//
	// 默认显示保存文案；`icon` 给出时额外加一个图标（默认不显示图标，保持与原有保存按钮一致）。
	import ActionIcon from './action_icon.svelte'
	import ActionGlyph from './action_glyph.svelte'
	import { cn } from '$helper/utils.js'
	import { Spinner } from '$ui/icon/animated/spinner/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { ButtonSize, ButtonVariant } from '$kit/button/index.js'

	let {
		action,
		icon,
		text,
		iconSize = 14,
		class: className,
		label,
		disabled = false,
		savedLabel,
		variant = 'ghost',
		size = 'default' as ButtonSize,
		holdMs = 1200,
		loadingMs = 220,
		onseffect,
		...rest
	}: {
		/// 保存动作；抛错即失败。
		action: () => Promise<void> | void
		/// 可选图标名（如 save）。
		icon?: string
		/// 按钮文案；缺省用 i18n 的「保存」。
		text?: string
		/// 图标边长（像素）。
		iconSize?: number
		class?: string
		/// 外部禁用；加载态另有内建禁用。
		disabled?: boolean
		label?: string
		savedLabel?: string
		/// 按钮外观，直接沿用 kit Button 的变体表。
		variant?: ButtonVariant
		/// 按钮尺寸档位，直接沿用 kit Button 的尺寸表。
		size?: ButtonSize
		holdMs?: number
		loadingMs?: number
		onseffect?: (phase: 'idle' | 'loading' | 'success' | 'error') => void
		/// 透传到 <button> 的其余属性（如 data-testid、aria-expanded）。
		[key: `data-${string}`]: string | undefined
	} = $props()

	const idleLabel = $derived(label ?? t('kit.action.save'))
	const doneLabel = $derived(savedLabel ?? t('kit.action.saved'))
	const content = $derived(text ?? idleLabel)
</script>

<ActionIcon
	{disabled}
	{variant}
	{size}
	{action}
	{loadingMs}
	{holdMs}
	{onseffect}
	class={cn('gap-1.5', className)}
	ariaLabel={idleLabel}
	successLabel={doneLabel}
	{...rest}
>
	{#snippet loading()}
		<Spinner size={iconSize} class="animate-spin" />
		{content}
	{/snippet}
	{#snippet success()}
		<ActionGlyph name="check" size={iconSize} />
		{content}
	{/snippet}
	{#snippet idle()}
		{#if icon}
			<ActionGlyph name={icon} size={iconSize} />
		{/if}
		{content}
	{/snippet}
</ActionIcon>