<script lang="ts">
	// 测试用宿主：给 FocusGroup 提供 ChainOfThought 的展开上下文。
	// rail 默认 'out'，与列表首项的焦点组一致，便于断言竖线只出现在焦点列。
	import { ChainOfThought, type ChainRail } from '$kit/chain-of-thought/index.js'
	import FocusGroup from '$kit/chat-message/focus_group.svelte'
	import type { ChainFocusGroup } from '$kit/chat-message/chain_work.js'

	let {
		group,
		streaming,
		rail = 'out',
	}: { group: ChainFocusGroup; streaming: boolean; rail?: ChainRail } = $props()
</script>

<ChainOfThought open={true}>
	<FocusGroup {group} {streaming} {rail} />
</ChainOfThought>
