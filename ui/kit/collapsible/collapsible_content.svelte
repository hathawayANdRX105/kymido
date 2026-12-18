<script lang="ts">
	// Collapsible 内容区：关闭时默认卸载；需要保留 DOM（动画/测量）时传 forceMount。
	import { Collapsible as CollapsiblePrimitive } from 'bits-ui'

	let { ref = $bindable(null), ...restProps }: CollapsiblePrimitive.ContentProps = $props()
</script>

<CollapsiblePrimitive.Content bind:ref data-slot="collapsible-content" {...restProps} />
