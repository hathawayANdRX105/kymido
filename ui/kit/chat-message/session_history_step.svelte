<script lang="ts">
	// session_history 工具条目：压缩后的历史读取面；独特图标 report-search。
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
	icon="report-search"
	label="session_history"
	entryKind="session_history"
	{onloaddetail}
	{rail}
/>
