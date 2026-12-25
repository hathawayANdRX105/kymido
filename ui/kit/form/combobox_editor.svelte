<script lang="ts">
	// ComboboxEditor follows the searchable Combobox pattern: Popover trigger +
	// Command.Input filtering + a single-select Command.Item with a check mark.
	import { tick } from 'svelte'
	import {
		EditorBeam,
		editorFocusClass,
		editorHoverClass,
		editorReducedFocusClass,
	} from '$kit/beam/index.js'
	import * as Command from '$kit/command/index.js'
	import * as Popover from '$kit/popover/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { cn } from '$helper/utils.js'

	let {
		options,
		value = $bindable(''),
		placeholder = '',
		searchPlaceholder = '',
		emptyLabel = '',
		id,
		disabled = false,
		class: className,
		onvaluechange,
	}: {
		options: { label: string; value: string }[]
		value?: string
		placeholder?: string
		searchPlaceholder?: string
		emptyLabel?: string
		id?: string
		disabled?: boolean
		class?: string
		/** 选中项变化时回调（非双向绑定的调用方同步自己的状态）。 */
		onvaluechange?: (value: string) => void
	} = $props()

	let open = $state(false)
	let triggerRef = $state<HTMLButtonElement>(null!)
	const selectedLabel = $derived(options.find((option) => option.value === value)?.label ?? '')

	// Close after selection and return focus to the trigger for keyboard users.
	function closeAndFocusTrigger(): void {
		open = false
		tick().then(() => triggerRef?.focus())
	}
</script>

<Popover.Root bind:open>
	<EditorBeam enabled={!disabled} active={open} class={className}>
		<Popover.Trigger
			bind:ref={triggerRef}
			{id}
			{disabled}
			role="combobox"
			aria-expanded={open}
			class={cn(
				'inline-flex h-8 w-full min-w-0 items-center justify-between gap-2 rounded-lg border border-line-default bg-input-surface px-2.5 py-1 text-left text-sm transition-colors outline-none disabled:pointer-events-none disabled:opacity-50',
				editorHoverClass,
				editorFocusClass,
				editorReducedFocusClass,
			)}
		>
			<span class={cn('truncate', !selectedLabel && 'text-muted-foreground')}>
				{selectedLabel || placeholder}
			</span>
			<Icon name="chevrons-up-down" size={14} class="shrink-0 opacity-50" />
		</Popover.Trigger>
	</EditorBeam>
	<Popover.Content class="w-(--bits-popover-trigger-width) min-w-48 p-0" align="start" onOpenAutoFocus={(event) => event.preventDefault()}>
		<Command.Root value={selectedLabel}>
			<Command.Input placeholder={searchPlaceholder || placeholder} />
			<Command.List>
				<Command.Empty>{emptyLabel}</Command.Empty>
				<Command.Group>
					{#each options as option (option.value)}
						<Command.Item
							value={option.value}
							onSelect={() => {
								value = option.value
								onvaluechange?.(option.value)
								closeAndFocusTrigger()
							}}
						>
							{option.label}
						</Command.Item>
					{/each}
				</Command.Group>
			</Command.List>
		</Command.Root>
	</Popover.Content>
</Popover.Root>
