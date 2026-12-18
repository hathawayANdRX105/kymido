<script lang="ts">
	// 删除别名确认。除了目标别名行，弹窗不持有其他状态；
	// 由页面执行 DELETE 并回写列表。
	import { FormDialog } from '$kit/form-dialog/index.js'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import type { AliasRow } from './view_model.js'

	let { onconfirm }: { onconfirm: (row: AliasRow) => Promise<void> } = $props()

	let open = $state(false)
	let target: AliasRow | null = $state(null)
	let busy = $state(false)
	let error = $state<string | null>(null)

	export function show(row: AliasRow): void {
		target = row
		busy = false
		error = null
		open = true
	}

	async function submit(): Promise<void> {
		if (!target) return
		busy = true
		error = null
		try {
			await onconfirm(target)
			open = false
		} catch (cause) {
			error = cause instanceof Error ? cause.message : String(cause)
		} finally {
			busy = false
		}
	}
</script>

<FormDialog
	bind:open
	title={t('relay.aliases.dialog.delete_title')}
	submitLabel={t('relay.common.delete')}
	submitVariant="destructive"
	{busy}
	onsubmit={submit}
	oncancel={() => (open = false)}
>
	<div class="space-y-2">
		<p class="text-sm">{formatKey(t('relay.aliases.dialog.delete_hint'), { name: target ? target.name : '' })}</p>
		{#if error}
			<p class="text-destructive text-xs">{error}</p>
		{/if}
	</div>
</FormDialog>