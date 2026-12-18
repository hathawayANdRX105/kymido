<script lang="ts">
	// 渠道弹窗「请求头」分区：外壳在这里，编辑逻辑在 $kit/headers-editor。
	import { FormPanel } from '$kit/form-panel/index.js'
	import { HeadersEditor, type HeaderRow } from '$kit/headers-editor/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { HeaderPresetDto } from '$api'

	export type { HeaderRow }

	let {
		headerPresets = [],
		rows = $bindable([]),
		selectedPresetKey = $bindable('__none__'),
	}: {
		headerPresets?: HeaderPresetDto[]
		rows?: HeaderRow[]
		selectedPresetKey?: string
	} = $props()
</script>

<FormPanel id="channel-headers" title={t('relay.channels.form.headers')}>
	<HeadersEditor
		presets={headerPresets}
		bind:rows
		bind:selectedPresetKey
		hint={t('relay.channels.form.headers_hint')}
	/>
</FormPanel>
