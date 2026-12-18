<script lang="ts">
	// Collapsible 根：唯一持有展开状态；内容与触发器必须放在它内部。
	// 状态经 bits-ui context 下发，外部可用 bind:open 读写。
	import { Collapsible as CollapsiblePrimitive } from 'bits-ui'

	let {
		ref = $bindable(null),
		open = $bindable(false),
		...restProps
	}: CollapsiblePrimitive.RootProps = $props()
</script>

<CollapsiblePrimitive.Root bind:ref bind:open data-slot="collapsible" {...restProps} />
