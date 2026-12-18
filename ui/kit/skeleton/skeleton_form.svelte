<script lang="ts">
	// 表单面板骨架：字段标签条 + 输入框条重复若干组。
	import { Skeleton } from '$kit/skeleton/index.js'

	let {
		fields = 4,
	}: { fields?: number } = $props()
</script>

<div class="space-y-3">
	{#each Array.from({ length: Math.max(1, fields) }, (_, index) => index) as field (field)}
		<div class="space-y-1.5">
			<Skeleton class="h-3 w-24" />
			<Skeleton class="h-9 w-full" />
		</div>
	{/each}
</div>
