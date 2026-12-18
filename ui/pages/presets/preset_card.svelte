<script lang="ts">
	// 预设卡片 —— 纯展示；点击整卡打开编辑抽屉。
	import * as Card from '$kit/card/index.js'
	import { ClickableCard } from '$kit/clickable-card/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { PresetDto } from '$api'

	let { row, onedit }: { row: PresetDto; onedit: (row: PresetDto) => void } = $props()
</script>

<ClickableCard label={t('relay.presets.edit')} onactivate={() => onedit(row)}>
	<Card.Header class="min-w-0">
		<div class="flex min-w-0 flex-col gap-2">
			<div class="flex min-w-0 items-center justify-between gap-2">
				<Card.Title class="min-w-0 flex-1 truncate text-base font-medium leading-normal" title={row.name}>{row.name}</Card.Title>
				<span class="shrink-0 text-xs text-muted-foreground">
					{t(`relay.presets.format.${row.format}`)}
				</span>
			</div>
			{#if row.body}
				<p class="preset-body min-w-0 text-muted-foreground text-xs" title={row.body}>{row.body}</p>
			{:else}
				<p class="min-w-0 text-muted-foreground text-xs">—</p>
			{/if}
		</div>
	</Card.Header>
</ClickableCard>

<style>
	.preset-body { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; line-clamp: 3; overflow: hidden; white-space: pre-wrap; line-height: 1.5; }
</style>
