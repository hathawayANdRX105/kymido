<script lang="ts">
	import { PAGE_SIZE_DEFAULT } from '$api'
	import { Button } from '$kit/button/index.js'
	import { formatKey, t } from '$i18n/index.svelte.js'

	let {
		page,
		total,
		loading,
		onpage,
	}: {
		page: number
		total: number
		loading: boolean
		onpage: (page: number) => void
	} = $props()

	const pages = $derived(Math.max(1, Math.ceil(total / PAGE_SIZE_DEFAULT)))
	const from = $derived(total === 0 ? 0 : (page - 1) * PAGE_SIZE_DEFAULT + 1)
	const to = $derived(Math.min(page * PAGE_SIZE_DEFAULT, total))
</script>

{#if total > 0}
	<div class="flex items-center justify-between gap-3 px-4 py-3">
		<div class="text-xs text-muted-foreground">
			{formatKey('relay.usage.pagination.range', { from, to, total })}
		</div>
		<div class="flex items-center gap-2">
			<span class="text-xs text-muted-foreground" aria-live="polite">{page} / {pages}</span>
			<div class="flex items-center gap-1">
				<Button
					variant="outline"
					size="sm"
					disabled={page <= 1 || loading}
					onclick={() => onpage(page - 1)}
				>
					{t('common.prev')}
				</Button>
				<Button
					variant="outline"
					size="sm"
					disabled={page >= pages || loading}
					onclick={() => onpage(page + 1)}
				>
					{t('common.next')}
				</Button>
			</div>
		</div>
	</div>
{/if}
