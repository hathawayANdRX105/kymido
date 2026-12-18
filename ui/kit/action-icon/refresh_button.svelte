<script lang="ts">
	// RefreshButton —— 刷新动作的三态按钮：刷新图标 → 转圈（或旋转图标）→ check。
	//
	// 加载态默认用内联转圈，保证点下去立刻有反馈；
	// `spinIcon` 给出时改为让该字形自转（如 refresh-cw），视觉上更贴近「刷新」语义。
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
		spinIcon = null,
		variant = 'ghost',
		size = 'default' as ButtonSize,
		holdMs = 900,
		loadingMs = 420,
		onseffect,
		...rest
	}: {
		/// 刷新动作；抛错即失败。
		action: () => Promise<void> | void
		/// 显示在图标右侧的文本；缺省用 i18n 的「刷新」。
		text?: string
		/// 图标边长（像素）。
		iconSize?: number
		class?: string
		/// 外部禁用；加载态另有内建禁用。
		disabled?: boolean
		label?: string
		/// 加载态旋转的字形名；为空时用内联转圈。
		spinIcon?: string | null
		/// 按钮外观，直接沿用 kit Button 的变体表。
		variant?: ButtonVariant
		/// 按钮尺寸档位，直接沿用 kit Button 的尺寸表。
		size?: ButtonSize
		holdMs?: number
		/// 刷新通常很快，留一个可感知的旋转时长。
		loadingMs?: number
		onseffect?: (phase: 'idle' | 'loading' | 'success' | 'error') => void
		/// 透传到 <button> 的其余属性（如 data-testid、aria-expanded）。
		[key: `data-${string}`]: string | undefined
	} = $props()

	const idleLabel = $derived(label ?? t('kit.action.refresh'))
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
	{...rest}
>
	{#snippet loading()}
		{#if spinIcon}
			<span class="inline-flex animate-spin">
				<ActionGlyph name={spinIcon} size={iconSize} />
			</span>
		{:else}
			<Spinner size={iconSize} class="animate-spin" />
		{/if}
		{content}
	{/snippet}
	{#snippet success()}
		<ActionGlyph name="check" size={iconSize} />
		{content}
	{/snippet}
	{#snippet idle()}
		<ActionGlyph name="refresh-cw" size={iconSize} />
		{content}
	{/snippet}
</ActionIcon>