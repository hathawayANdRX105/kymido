<script lang="ts">
	import { cn } from '$helper/utils.js'
	import { LlmIcon, type LlmIconName } from '$ui/icon/index.js'
	import {
		EditorBeam,
		editorFocusClass,
		editorHoverClass,
		editorGrowClass,
		editorReducedFocusClass,
		editorSelectedClass,
	} from '$kit/beam/index.js'

	let {
		options,
		value = $bindable([]),
		disabled = false,
		size = 'default',
		compactOnMobile = false,
		selectionMode = 'multiple',
		onvaluechange,
		class: className,
		buttonClass,
	}: {
		options: { label: string; value: string; icon?: LlmIconName }[]
		value?: string[]
		disabled?: boolean
		size?: 'default' | 'sm'
		/** 覆盖单个选项按钮的额外样式（如自定义内边距）。 */
		buttonClass?: string
		/** On small screens, options with icons show only the icon. */
		compactOnMobile?: boolean
		/** Single-select mode allows clicking the selected option again to clear it. */
		selectionMode?: 'multiple' | 'single'
		onvaluechange?: (value: string[]) => void
		class?: string
	} = $props()

	function toggle(option: string) {
		const selected = value.includes(option)
		const next = selectionMode === 'single'
			? selected
				? []
				: [option]
			: selected
				? value.filter((item) => item !== option)
				: [...value, option]
		value = next
		onvaluechange?.(next)
	}
</script>

<div class={cn('flex flex-wrap gap-2', className)}>
	{#each options as option (option.value)}
		{@const selected = value.includes(option.value)}
		<EditorBeam enabled={!disabled} active={selected} class="rounded-lg">
			<button
				type="button"
				class={cn(
					'min-w-0 rounded-lg border border-solid text-left font-medium transition-colors outline-none disabled:pointer-events-none disabled:opacity-50 sm:text-center',
					editorGrowClass,
					size === 'sm' ? 'min-h-8 px-2 py-1 text-xs' : 'min-h-10 px-3 py-2 text-sm',
					buttonClass,
					editorFocusClass,
					editorReducedFocusClass,
					// Ghost-card selection ladder: hover raises a gray border and surface,
					// selection raises both one step further (bright border, muted surface).
					selected
						? cn(editorSelectedClass, 'bg-muted text-foreground')
						: cn(editorHoverClass, 'border-transparent text-muted-foreground hover:bg-muted/50 hover:text-foreground'),
				)}
				aria-label={option.label}
				title={option.label}
				aria-pressed={selected}
				data-selected={selected}
				disabled={disabled}
				onclick={() => toggle(option.value)}
			>
				<span class="flex items-center justify-center">
					{#if option.icon}
						<span class={cn('text-foreground flex shrink-0 items-center justify-center rounded', size === 'sm' ? 'size-5' : 'size-6')}>
							<LlmIcon name={option.icon} size={size === 'sm' ? 18 : 20} />
						</span>
					{/if}
					{#if option.label}
						<span class={cn('inline-block whitespace-nowrap', option.icon && 'pl-1.5', compactOnMobile && option.icon && 'mobile-icon-label')}>{option.label}</span>
					{/if}
				</span>
			</button>
		</EditorBeam>
	{/each}
</div>

<style>
	@media (max-width: 639px), (hover: none) and (pointer: coarse) {
		.mobile-icon-label {
			display: none;
		}
	}
</style>
