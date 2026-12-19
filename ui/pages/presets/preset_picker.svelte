<script lang="ts">
	// PresetPicker —— 字段旁的预设选择器：按 kind 列出预设供套用。
	import { Button } from '$kit/button/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { listPresets, type PresetDto } from '$api'

	let {
		kind,
		onapply,
	}: {
		kind: string
		onapply: (preset: PresetDto) => void
	} = $props()

	let presets = $state.raw<PresetDto[]>([])
	let refreshSeq = 0
	async function refresh(currentKind: string): Promise<void> {
		const seq = ++refreshSeq
		try {
			const rows = await listPresets(currentKind)
			if (seq === refreshSeq) presets = rows
		} catch {
			if (seq === refreshSeq) presets = []
		}
	}

	// kind 是 prop，变化时重新加载；序号丢弃过期响应。
	$effect(() => void refresh(kind))
</script>

<div class="flex min-w-0 flex-wrap items-center gap-2">
	<span class="text-xs text-muted-foreground">{t('relay.presets.picker.apply')}</span>
	{#if presets.length === 0}
		<span class="text-xs text-muted-foreground">{t('relay.presets.picker.empty')}</span>
	{:else}
		{#each presets as preset (preset.key)}
			<Button variant="outline" size="xs" onclick={() => onapply(preset)}>
				{preset.name}
			</Button>
		{/each}
	{/if}
</div>
