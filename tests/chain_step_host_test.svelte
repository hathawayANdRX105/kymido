<script lang="ts">
	// 测试用宿主：给 ChainOfThoughtStep 提供展开上下文，验证展开面板与嵌套子条目两种位置。
	import { ChainOfThought, ChainOfThoughtStep } from '$kit/chain-of-thought/index.js'

	let { nested = false }: { nested?: boolean } = $props()
</script>

<ChainOfThought open={true}>
	<ChainOfThoughtStep label="工具" rail="both" defaultOpen {nested}>
		<p data-panel-body>面板内容</p>
	</ChainOfThoughtStep>
</ChainOfThought>
