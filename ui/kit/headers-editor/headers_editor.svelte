<script lang="ts">
	// 请求头编辑：预设按钮组 + JSON 编辑框（{"name": "value"}）。
	// 预设数据由调用方提供，本组件不认识任何 API。
	import { Spring } from 'svelte/motion'
	import { ChoiceButton } from '$kit/form/index.js'
	import { Textarea } from '$kit/textarea/index.js'
	import { presetHeaderRows } from '$helper/preset_headers.js'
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
	let text = $state(rowsToJSON(rows))

	// HeaderRow[] → JSON 字符串（2 空格缩进）。
	function rowsToJSON(list: HeaderRow[]): string {
		const obj: Record<string, string> = {}
		for (const row of list) {
			if (row.name.trim()) obj[row.name.trim()] = row.value
		}
		return Object.keys(obj).length > 0 ? JSON.stringify(obj, null, 2) : ''
	}

	// JSON 字符串 → HeaderRow[]；空文本或非法 JSON 都按空处理（编辑中不打断输入）。
	function jsonToRows(value: string): HeaderRow[] {
		if (!value.trim()) return []
		try {
			const parsed = JSON.parse(value) as unknown
			if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return []
			return Object.entries(parsed as Record<string, unknown>)
				.filter((entry): entry is [string, string] => typeof entry[1] === 'string')
				.map(([name, value]) => ({ name: name.trim(), value }))
				.filter((row) => row.name)
		} catch {
			return []
		}
	}

	function onInput(value: string): void {
		text = value
		rows = jsonToRows(value)
	}

	// 当前选中的预设（selectedPresetKey 匹配时）；选中即锁定 textarea，只读展示预设 JSON。
	const lockedPreset = $derived(presets.find((entry) => entry.key === selectedPresetKey))
	// Kymido 预设始终锁定（固定后端默认出站头，不可解锁编辑）。
	const lockedOnly = $derived(lockedPreset?.name === 'Kymido')
	// 锁定时始终展示预设自己的 JSON（含空对象 {}），不跟随编辑态 text。
	const displayText = $derived(lockedPreset ? prettyHeaders(lockedPreset.headers) : text)

	// 预设 JSON 美化展示（2 空格缩进）；空对象显示 {}。
	function prettyHeaders(raw: string): string {
		try {
			const parsed = JSON.parse(raw) as unknown
			if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return raw
			return JSON.stringify(parsed, null, 2)
		} catch {
			return raw
		}
	}

	// 点选预设：用预设内容替换当前行（切换预设不留旧头；空对象 = 清空自定义头，回到默认）。
	// Kymido 预设（固定后端默认出站头）不可解锁编辑，再点也不解除。
	function applyHeaderPreset(presetKey: string): void {
		if (selectedPresetKey === presetKey) {
			if (lockedOnly) return
			selectedPresetKey = '__none__'
			return
		}
		selectedPresetKey = presetKey
		presetPop.set(1.12, { instant: true })
		presetPop.set(1)
		const preset = presets.find((entry) => entry.key === presetKey)
		if (!preset) return
		rows = presetHeaderRows(preset.headers)
		text = prettyHeaders(preset.headers)
	}

	// 没有任何自定义头时默认选中第一个预设（通常就是默认/透传预设）；
	// 已有头（编辑旧渠道）不强行选中，由调用方匹配预设。
	$effect(() => {
		if (selectedPresetKey === '__none__' && presets.length > 0 && rows.length === 0) {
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
		value={displayText}
		oninput={(event: Event) => onInput((event.currentTarget as HTMLTextAreaElement).value)}
		rows={6}
		disabled={lockedPreset !== undefined}
		class="font-mono text-xs"
		placeholder={`{
  "Authorization": "Bearer ...",
  "X-Request-Id": "..."
}`}
	/>
</div>
