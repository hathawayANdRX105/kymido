<script lang="ts">
	// help 工具条目：常驻用法查询；独特图标 help-square-rounded。
	import type { ChainRail } from '$kit/chain-of-thought/index.js'
	import ToolCommandStep from './tool_command_step.svelte'
	import type { ChatDetailLoader, ChatToolPart } from './types.js'

	let {
		part,
		active,
		onloaddetail,
		rail = 'none',
	}: { part: ChatToolPart; active: boolean; onloaddetail?: ChatDetailLoader; rail?: ChainRail } = $props()
</script>

<ToolCommandStep
	{part}
	{active}
	icon="help-square-rounded"
	label="help"
	entryKind="help"
	{onloaddetail}
	{rail}
/>
