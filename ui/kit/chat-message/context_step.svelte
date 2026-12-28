<script lang="ts">
	// context 工具条目：内部压缩会话的结构化写入；独特图标 bright-star。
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
	icon="bright-star"
	label="context"
	entryKind="context"
	{onloaddetail}
	{rail}
/>
