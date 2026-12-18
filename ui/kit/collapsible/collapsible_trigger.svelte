<script lang="ts">
	// Collapsible 触发器：自带 aria-expanded/aria-controls 与键盘交互，点击切换根状态。
	import { Collapsible as CollapsiblePrimitive } from 'bits-ui'

	let { ref = $bindable(null), ...restProps }: CollapsiblePrimitive.TriggerProps = $props()
</script>

<CollapsiblePrimitive.Trigger bind:ref data-slot="collapsible-trigger" {...restProps} />
