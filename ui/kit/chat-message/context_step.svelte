<script lang="ts">
	// context 工具条目：内部压缩会话的结构化写入；独特图标 context（pulsoicon book-open-text）。
	import ToolCommandStep from './tool_command_step.svelte'
	import type { ChatDetailLoader, ChatToolPart } from './types.js'

	let {
		part,
		active,
		onloaddetail,
		rail = true,
	}: { part: ChatToolPart; active: boolean; onloaddetail?: ChatDetailLoader; rail?: boolean } = $props()
</script>

<ToolCommandStep
	{part}
	{active}
	icon="context"
	label="context"
	entryKind="context"
	{onloaddetail}
	{rail}
/>
