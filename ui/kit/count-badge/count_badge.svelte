<script lang="ts">
	// CountBadge — 徽章行末尾使用的数字尾巴。
	// `mode="total"` 渲染总数；`mode="plus"` 渲染 `+隐藏数/总数`。
	import { Badge } from '$kit/badge/index.js'

	let {
		value,
		mode = 'total',
	}: {
		/** 总数，或 `mode="plus"` 时的 `隐藏数/总数` 尾巴。 */
		value: number | string
		mode?: 'total' | 'plus'
	} = $props()
</script>

<Badge variant="outline" class="shrink-0 rounded-sm px-1.5 py-0 text-[0.65rem] font-normal">
	{mode === 'plus' ? `+${value}` : value}
</Badge>
