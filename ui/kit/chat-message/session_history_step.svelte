<script lang="ts">
	// session_history 工具条目：压缩后的历史读取面；独特图标 history（pulsoicon rotate-ccw-clock）。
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
	icon="history"
	label="session_history"
	entryKind="session_history"
	{onloaddetail}
	{rail}
/>
