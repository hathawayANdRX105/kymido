<script lang="ts">
	// 测试用宿主：给 ChainWorkList 提供 ChainOfThought 的展开上下文。
	import { ChainOfThought } from '$kit/chain-of-thought/index.js'
	import ChainWorkList from '$kit/chat-message/chain_work_list.svelte'
	import type { ChainWork } from '$kit/chat-message/chain_work.js'

	let { work, streaming = false }: { work: ChainWork; streaming?: boolean } = $props()
</script>

<ChainOfThought open={true}>
	<ChainWorkList {work} {streaming} />
</ChainOfThought>
