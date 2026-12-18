<script lang="ts">
	// PresetPicker —— 字段旁的预设选择器：按 kind 列出预设供套用，
	// 传入 saveCurrent 时允许把当前字段值存成预设。
	import { Button } from '$kit/button/index.js'
	import { Input } from '$kit/input/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { createPreset, errorMessage, listPresets, type PresetDto } from '$api'
	import { presetKind } from './kinks.js'

	let {
		kind,
		onapply,
		saveCurrent,
	}: {
		kind: string
		onapply: (preset: PresetDto) => void
		saveCurrent?: () => string | null
	} = $props()

	let presets = $state.raw<PresetDto[]>([])
	let saveOpen = $state(false)
	let saveName = $state('')
	let saveError = $state<string | null>(null)
	let busy = $state(false)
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

	async function save(): Promise<void> {
		const body = saveCurrent?.()
		const name = saveName.trim()
		if (body == null || !name) return
		busy = true
		saveError = null
		try {
			await createPreset({ kind, name, body, format: presetKind(kind)?.format ?? 'text' })
			saveName = ''
			saveOpen = false
			await refresh(kind)
		} catch (error) {
			saveError = errorMessage(error)
		} finally {
			busy = false
		}
	}
</script>

<div class="flex min-w-0 flex-wrap items-center gap-2">
	<span class="text-xs text-muted-foreground">{t('relay.presets.picker.apply')}</span>
	{#if presets.length === 0}
		<span class="text-xs text-muted-foreground">{t('relay.presets.picker.empty')}</span>
	{:else}
		{#each presets as preset (preset.key)}
			<Button variant="outline" size="xs" disabled={busy} onclick={() => onapply(preset)}>
				{preset.name}
			</Button>
		{/each}
	{/if}
	{#if saveCurrent}
		<Button variant="ghost" size="xs" disabled={busy} onclick={() => (saveOpen = !saveOpen)}>
			{t('relay.presets.picker.save_current')}
		</Button>
	{/if}
	{#if saveOpen}
		<div class="flex min-w-0 items-center gap-1.5">
			<Input
				class="h-7"
				wrapperClass="w-40"
				placeholder={t('relay.presets.name')}
				bind:value={saveName}
				aria-label={t('relay.presets.name')}
			/>
			<Button variant="outline" size="xs" disabled={busy || !saveName.trim()} onclick={() => void save()}>
				{t('relay.presets.save')}
			</Button>
		</div>
	{/if}
	{#if saveError}
		<span class="text-destructive text-xs">{saveError}</span>
	{/if}
</div>
