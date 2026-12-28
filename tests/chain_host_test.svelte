<script lang="ts">
	// 测试用宿主：给 FocusGroup 提供 ChainOfThought 的展开上下文。
	import { ChainOfThought } from '$kit/chain-of-thought/index.js'
	import FocusGroup from '$kit/chat-message/focus_group.svelte'
	import type { ChainFocusGroup } from '$kit/chat-message/chain_work.js'

	let { group, streaming }: { group: ChainFocusGroup; streaming: boolean } = $props()
</script>

<ChainOfThought open={true}>
	<FocusGroup {group} {streaming} />
</ChainOfThought>
