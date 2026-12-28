<script lang="ts">
	// help 工具条目：常驻用法查询；独特图标 circle-help（pulsoicon circle-question-mark）。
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
	icon="circle-help"
	label="help"
	entryKind="help"
	{onloaddetail}
	{rail}
/>
