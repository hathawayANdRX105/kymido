<script lang="ts">
	// 渠道弹窗「测活」分区：三个独立面板（板块间 8px，由 FormPanel 的
	// .form-fields 统一管），均不写描述——
	// 1. 测试 prompt：测活模型复合输入 + 提示词预设按钮组（选中后锁定只读展示）+ 立即测试按钮；
	// 2. 请求头：本次测活实际发往上游的自定义请求头（只读 JSON，来自渠道 settings）；
	// 3. 响应情况：状态码、耗时、模型名与回复正文 / 错误信息。
	// 探活状态收敛在本组件。
	import { FormPanel } from '$kit/form-panel/index.js'
	import { Button } from '$kit/button/index.js'
	import { ChoiceButton, ComboboxEditor } from '$kit/form/index.js'
	import { Textarea } from '$kit/textarea/index.js'
	import * as Field from '$kit/field/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { Spinner } from '$ui/icon/animated/spinner/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { errorMessage, type MonitorProbeDraftRequest, type MonitorProbeResultDto, type ProbePromptPresetDto } from '$api'
	import ProbeResultPanel from './probe_result_panel.svelte'

	let {
		testModel = $bindable(''),
		modelOptions,
		editing = null,
		probePromptPresets = [],
		onprobe,
		onprobedraft,
		channelType = 'openai',
		baseUrl = '',
		keys = '',
		settings,
	}: {
		testModel?: string
		modelOptions: { label: string; value: string }[]
		editing?: { key: string } | null
		/** 测活提示词预设（kind channels.probe_prompt，body 即 prompt）。 */
		probePromptPresets?: ProbePromptPresetDto[]
		onprobe?: (key: string, model?: string, prompt?: string) => Promise<MonitorProbeResultDto>
		/** 尚未保存的渠道：用表单当前值测活（不写渠道历史）。 */
		onprobedraft?: (body: MonitorProbeDraftRequest) => Promise<MonitorProbeResultDto>
		channelType?: string
		baseUrl?: string
		keys?: string
		settings?: Record<string, unknown>
	} = $props()

	let probing = $state(false)
	let probeResult = $state<MonitorProbeResultDto | null>(null)
	let probeError = $state<string | null>(null)
	// 选中的测活提示词预设 key；空（或已不存在）时回落到第一条预设。
	let selectedPromptKey = $state('')
	// 草稿编辑：null 时跟随预设（锁定只读）；再次点击选中预设解锁为可编辑草稿。
	let promptDraft = $state<string | null>(null)

	function activePrompt(): ProbePromptPresetDto | undefined {
		return (
			probePromptPresets.find((preset) => preset.key === selectedPromptKey) ??
			probePromptPresets[0]
		)
	}

	function currentPrompt(): string {
		return promptDraft ?? activePrompt()?.prompt ?? ''
	}

	// 点预设：选中未选中的切换锁定预览；再点已选中的解锁为草稿编辑（与请求头预设一致）。
	function selectPromptPreset(preset: ProbePromptPresetDto): void {
		if (promptDraft !== null || activePrompt()?.key !== preset.key) {
			selectedPromptKey = preset.key
			promptDraft = null
			return
		}
		promptDraft = preset.prompt
	}

	// 渠道自定义请求头（settings.headers），只读展示为 JSON；无自定义头时显示后端
	// 默认出站头（与 g1_model_request.upstream.DEFAULT_USER_AGENT 保持一致），不可编辑。
	const DEFAULT_HEADERS_JSON = JSON.stringify({ 'user-agent': 'kymido/0.1' }, null, 2)
	const headersJSON = $derived.by(() => {
		const raw = settings?.headers
		if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return DEFAULT_HEADERS_JSON
		const entries = Object.entries(raw as Record<string, unknown>).filter(
			(entry): entry is [string, string] => typeof entry[1] === 'string',
		)
		return entries.length > 0 ? JSON.stringify(Object.fromEntries(entries), null, 2) : ''
	})

	async function handleProbeNow(): Promise<void> {
		if (probing) return
		probing = true
		probeResult = null
		probeError = null
		try {
			if (editing && onprobe) {
				probeResult = await onprobe(editing.key, testModel.trim() || undefined, currentPrompt() || undefined)
			} else if (onprobedraft) {
				const firstKey =
					keys
						.split('\n')
						.map((line) => line.trim())
						.find(Boolean) ?? ''
				const model = testModel.trim() || modelOptions[0]?.value || ''
				probeResult = await onprobedraft({
					channel_type: channelType,
					base_url: baseUrl.trim(),
					api_key: firstKey,
					model: model || undefined,
					prompt: currentPrompt() || undefined,
					settings,
				})
			}
		} catch (cause) {
			probeError = errorMessage(cause)
		} finally {
			probing = false
		}
	}
</script>

<FormPanel id="channel-advanced" title={t('relay.channels.form.section_advanced')}>
	<Field.Field>
		<div class="flex items-center gap-2">
			<ComboboxEditor
				id="channel-test-model"
				class="min-w-0 flex-1"
				options={modelOptions}
				bind:value={testModel}
				placeholder="gpt-4o-mini"
				searchPlaceholder={t('relay.channels.form.test_model_search')}
				emptyLabel={t('relay.channels.form.test_model_empty')}
			/>
			{#if (editing && onprobe) || onprobedraft}
				<Button
					type="button"
					variant="outline"
					size="sm"
					disabled={probing}
					aria-label={probing ? t('relay.channels.form.testing_model') : t('relay.channels.form.test_model_btn')}
					onclick={handleProbeNow}
				>
					{#if probing}
						<Spinner size={14} class="animate-spin" />
					{:else}
						<Icon name="flask-conical" size={14} />
					{/if}
					{probing ? t('relay.channels.form.testing_model') : t('relay.channels.form.test_model_btn')}
				</Button>
			{/if}
		</div>
	</Field.Field>

	<Field.Field data-testid="probe-prompt-panel">
		{#if probePromptPresets.length > 0}
			<div class="flex flex-wrap items-center gap-1.5" role="group" aria-label={t('relay.channels.form.probe_prompt')}>
				{#each probePromptPresets as preset (preset.key)}
					<ChoiceButton
						label={preset.name}
						selected={activePrompt()?.key === preset.key}
						onclick={() => selectPromptPreset(preset)}
					/>
				{/each}
			</div>
			{#if currentPrompt() || promptDraft !== null}
				{#if promptDraft === null}
					<Textarea
						aria-label={t('relay.channels.form.probe_prompt')}
						value={currentPrompt()}
						rows={4}
						disabled
						class="font-mono text-xs"
					/>
				{:else}
					<Textarea
						aria-label={t('relay.channels.form.probe_prompt')}
						bind:value={promptDraft}
						rows={4}
						class="font-mono text-xs"
					/>
				{/if}
			{/if}
		{:else}
			<p class="text-muted-foreground text-xs">{t('relay.channels.form.probe_prompt_no_presets')}</p>
		{/if}
	</Field.Field>

	<Field.Field data-testid="probe-headers-panel">
		<Textarea
			value={headersJSON}
			rows={4}
			disabled
			class="font-mono text-xs"
			aria-label={t('relay.channels.form.headers')}
		/>
	</Field.Field>

	<Field.Field data-testid="probe-response-panel">
		{#if probeResult || probeError}
			<ProbeResultPanel result={probeResult} error={probeError} />
		{:else}
			<Textarea
				rows={4}
				disabled
				aria-label={t('relay.channels.form.section_advanced')}
				placeholder={t('relay.channels.form.probe_response_empty')}
			/>
		{/if}
	</Field.Field>
</FormPanel>
