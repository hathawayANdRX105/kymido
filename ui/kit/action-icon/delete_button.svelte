<script lang="ts">
	// DeleteButton —— 删除动作的三态按钮：垃圾桶 → 转圈 → check。
	//
	// 默认是图标按钮；给出 `label` 文本时图标在左、文本在右，三个阶段都保留文本。
	import ActionIcon from './action_icon.svelte'
	import ActionGlyph from './action_glyph.svelte'
	import { cn } from '$helper/utils.js'
	import { Spinner } from '$ui/icon/animated/spinner/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { ButtonSize, ButtonVariant } from '$kit/button/index.js'

	let {
		action,
		text,
		iconSize = 14,
		class: className,
		label,
		disabled = false,
		variant = 'ghost',
		size = 'default' as ButtonSize,
		holdMs = 1200,
		loadingMs = 220,
		onseffect,
		...rest
	}: {
		/// 删除动作；抛错即失败。
		action: () => Promise<void> | void
		/// 显示在图标右侧的文本。
		text?: string
		/// 图标边长（像素）。
		iconSize?: number
		class?: string
		/// 外部禁用；加载态另有内建禁用。
		disabled?: boolean
		label?: string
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

	const idleLabel = $derived(label ?? t('kit.action.delete'))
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
	{...rest}
>
	{#snippet loading()}
		<Spinner size={iconSize} class="animate-spin" />
		{#if text}{text}{/if}
	{/snippet}
	{#snippet success()}
		<ActionGlyph name="check" size={iconSize} />
		{#if text}{text}{/if}
	{/snippet}
	{#snippet idle()}
		<ActionGlyph name="trash-2" size={iconSize} />
		{#if text}{text}{/if}
	{/snippet}
</ActionIcon>