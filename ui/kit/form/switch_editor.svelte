<script lang="ts">
	import { cn } from '$helper/utils.js'
	import {
		EditorBeam,
		editorFocusClass,
		editorHoverClass,
		editorReducedFocusClass,
		editorSelectedClass,
	} from '$kit/beam/index.js'

	let {
		id = undefined,
		label,
		checked = $bindable(false),
		disabled = false,
		class: className,
	}: {
		id?: string
		label: string
		checked?: boolean
		disabled?: boolean
		class?: string
	} = $props()
</script>

<EditorBeam enabled={!disabled && checked} active={checked} class="w-full">
	<button
		{id}
		type="button"
		class={cn(
			'flex min-h-11 w-full cursor-pointer items-center justify-between gap-3 rounded-lg border bg-background/40 px-3 py-2 text-left transition-colors outline-none disabled:cursor-not-allowed disabled:opacity-60 sm:gap-4',
			editorFocusClass,
			editorReducedFocusClass,
			checked ? editorSelectedClass : cn('border-line-default', editorHoverClass),
			className,
		)}
		role="switch"
		aria-checked={checked}
		{disabled}
		data-state={checked ? 'checked' : 'unchecked'}
		onclick={() => (checked = !checked)}
	>
		<span class="min-w-0 break-words text-sm font-medium leading-snug">{label}</span>
		<span class="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border border-transparent bg-input transition-colors data-[state=checked]:bg-primary" data-state={checked ? 'checked' : 'unchecked'} aria-hidden="true">
			<span class="pointer-events-none block size-4 rounded-full bg-background shadow-sm transition-transform data-[state=checked]:translate-x-4 data-[state=unchecked]:translate-x-0" data-state={checked ? 'checked' : 'unchecked'}></span>
		</span>
	</button>
</EditorBeam>
