<script lang="ts">
	import { Button } from '$kit/button/index.js'
	import {
		EditorBeam,
		editorFocusClass,
		editorHoverClass,
		editorGrowClass,
		editorReducedFocusClass,
		editorSelectedClass,
	} from '$kit/beam/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { cn } from '$helper/utils.js'

	type Props = {
		label: string
		selected: boolean
		disabled?: boolean
		onclick: () => void
		style?: string
		class?: string
		labelClass?: string
		showCheck?: boolean
		showGrow?: boolean
		activateOnHover?: boolean
		title?: string
		'aria-label'?: string
		'data-channel'?: string
	}

	let {
		label,
		selected,
		disabled = false,
		onclick,
		style,
		class: className,
		labelClass,
		showCheck = true,
		showGrow = true,
		activateOnHover = false,
		title,
		'aria-label': ariaLabel,
		'data-channel': dataChannel,
	}: Props = $props()
</script>

<EditorBeam enabled={!disabled} active={selected} {activateOnHover}>
	<Button
		type="button"
		variant="ghost"
		size="sm"
		{title}
		aria-label={ariaLabel}
		data-channel={dataChannel}
		class={cn(
			'min-w-0 gap-1.5 text-xs focus-visible:ring-0 outline-none',
			showGrow && editorGrowClass,
			editorFocusClass,
			editorReducedFocusClass,
			// Ghost-card selection ladder: hover raises a gray border and surface,
			// selection raises both one step further (bright border, muted surface).
			selected
				? cn(editorSelectedClass, 'bg-muted text-foreground')
				: cn(editorHoverClass, 'text-muted-foreground hover:bg-muted/50 hover:text-foreground'),
			className,
		)}
		aria-pressed={selected}
		data-selected={selected}
		{style}
		{disabled}
		{onclick}
	>
		<span class={labelClass ?? 'truncate'}>{label}</span>
		{#if selected && showCheck}
			<Icon name="check" size={13} class="text-muted-foreground" />
		{/if}
	</Button>
</EditorBeam>
