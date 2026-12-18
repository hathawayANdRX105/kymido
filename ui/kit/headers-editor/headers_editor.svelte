<script lang="ts">
	// 请求头编辑：预设按钮组 + 文本输入框（每行 `name: value`）。
	// 预设数据由调用方提供，本组件不认识任何 API。
	import { Spring } from 'svelte/motion'
	import { ChoiceButton } from '$kit/form/index.js'
	import { Textarea } from '$kit/textarea/index.js'
	import { parsePresetHeaders } from '$helper/preset_headers.js'
	import { t } from '$i18n/index.svelte.js'

	export type HeaderRow = { name: string; value: string }
	export type HeaderPreset = { key: string; name: string; headers: string }

	let {
		presets = [],
		rows = $bindable([]),
		selectedPresetKey = $bindable('__none__'),
		hint = '',
	}: {
		presets?: HeaderPreset[]
		rows?: HeaderRow[]
		selectedPresetKey?: string
		hint?: string
	} = $props()

	// 预设选中项切换的弹放动效；仅新选中项读取进度。
	const presetPop = new Spring(1, { stiffness: 0.2, damping: 0.35 })
	let text = $state(rowsToText(rows))

	function rowsToText(list: HeaderRow[]): string {
		return list
			.filter((row) => row.name.trim())
			.map((row) => `${row.name.trim()}: ${row.value}`)
			.join('\n')
	}

	function textToRows(value: string): HeaderRow[] {
		return value
			.split('\n')
			.map((line) => line.trim())
			.filter(Boolean)
			.map((line) => {
				const colon = line.indexOf(':')
				return colon < 0
					? { name: line, value: '' }
					: { name: line.slice(0, colon).trim(), value: line.slice(colon + 1).trim() }
			})
			.filter((row) => row.name)
	}

	function onInput(value: string): void {
		text = value
		rows = textToRows(value)
	}

	// 点选预设：按预设 headers 与现有行合并去重，并弹放一下。
	function applyHeaderPreset(presetKey: string): void {
		selectedPresetKey = presetKey
		if (presetKey === '__none__') return
		presetPop.set(1.12, { instant: true })
		presetPop.set(1)
		const preset = presets.find((entry) => entry.key === presetKey)
		if (!preset) return
		const merged = new Map(
			rows.filter((row) => row.name.trim()).map((row) => [row.name.trim(), row.value] as const),
		)
		for (const [name, value] of Object.entries(parsePresetHeaders(preset.headers))) {
			merged.set(name, value)
		}
		rows = [...merged.entries()].map(([name, value]) => ({ name, value }))
		text = rowsToText(rows)
	}

	// 首次拿到预设时默认落在第一项。
	$effect(() => {
		if (selectedPresetKey === '__none__' && presets.length > 0) {
			selectedPresetKey = presets[0].key
		}
	})
</script>

<div class="flex flex-col gap-2">
	{#if hint}
		<p class="text-xs text-muted-foreground">{hint}</p>
	{/if}
	{#if presets.length > 0}
		<div class="flex flex-wrap items-center gap-1.5" role="group">
			{#each presets as preset (preset.key)}
				<ChoiceButton
					label={preset.name}
					selected={selectedPresetKey === preset.key}
					style={selectedPresetKey === preset.key ? `transform: scale(${presetPop.current})` : undefined}
					onclick={() => applyHeaderPreset(preset.key)}
				/>
			{/each}
		</div>
	{/if}
	<Textarea
		aria-label={t('relay.channels.form.headers')}
		value={text}
		oninput={(event: Event) => onInput((event.currentTarget as HTMLTextAreaElement).value)}
		rows={4}
		class="font-mono text-xs"
		placeholder="Authorization: Bearer ...&#10;X-Request-Id: ..."
	/>
</div>
