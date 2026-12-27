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
	import { cn } from '$helper/utils.js'
	import type { Snippet } from 'svelte'

	type Props = {
		label: string
		selected: boolean
		disabled?: boolean
		onclick: () => void
		style?: string
		class?: string
		labelClass?: string
		showGrow?: boolean
		activateOnHover?: boolean
		title?: string
		'aria-label'?: string
		'data-channel'?: string
		'data-testid'?: string
		'data-open'?: boolean
		/** 标签右侧的附加内容（计数、状态点等）。 */
		children?: Snippet
	}

	let {
		label,
		selected,
		disabled = false,
		onclick,
		style,
		class: className,
		labelClass,
		showGrow = true,
		activateOnHover = false,
		title,
		'aria-label': ariaLabel,
		'data-channel': dataChannel,
		'data-testid': testid,
		'data-open': dataOpen,
		children,
	}: Props = $props()
</script>

<!-- 选中才点亮 beam；未选中不亮（键盘焦点另有 reduced-focus 描边兜底）。 -->
<EditorBeam enabled={!disabled && selected} active={selected} {activateOnHover}>
	<Button
		type="button"
		variant="ghost"
		size="sm"
		{title}
		aria-label={ariaLabel}
		data-channel={dataChannel}
		data-testid={testid}
		data-open={dataOpen}
		class={cn(
			'min-w-0 gap-1.5 text-xs focus-visible:ring-0 outline-none',
			// 底部 border-grow 只在选中时出现（两端内缩）；未选中 hover 也不出光带。
			showGrow && selected && cn(editorGrowClass, 'after:inset-x-1.5 hover:after:scale-x-100'),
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
		{@render children?.()}
	</Button>
</EditorBeam>
