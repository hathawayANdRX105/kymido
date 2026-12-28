<script lang="ts">
	// goal 工具条目：MCP 任务状态工具的入口（focus_extend / show / done 等），
	// 使用 pulsoicon 的 goal / focus 字形；完成调用仍显示 goal done。
	import ToolCommandStep from './tool_command_step.svelte'
	import { goalActionIcon } from './tool_icons.js'
	import { toolKind } from './tool_summary.js'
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
	icon={goalActionIcon(part.tool)}
	label={toolKind(part.tool)}
	entryKind="goal"
	{onloaddetail}
	{rail}
/>
