<script lang="ts">
	// 渠道弹窗「测活」分区：测活模型复合输入（ComboboxEditor：输入 + 下拉过滤单选）、
	// 立即测试按钮、测试结果与探活历史、备注。探活状态收敛在本组件。
	import { FormPanel } from '$kit/form-panel/index.js'
	import { Button } from '$kit/button/index.js'
	import { Badge } from '$kit/badge/index.js'
	import { Input } from '$kit/input/index.js'
	import { ComboboxEditor } from '$kit/form/index.js'
	import * as Field from '$kit/field/index.js'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { errorMessage, type MonitorHistoryDto, type MonitorProbeDraftRequest, type MonitorProbeResultDto } from '$api'

	let {
		testModel = $bindable(''),
		remark = $bindable(''),
		modelOptions,
		editing = null,
		monitors = {},
		onprobe,
		onprobedraft,
		channelType = 'openai',
		baseUrl = '',
		keys = '',
		settings,
	}: {
		testModel?: string
		remark?: string
		modelOptions: { label: string; value: string }[]
		editing?: { key: string } | null
		monitors?: Record<string, { history: MonitorHistoryDto[] }>
		onprobe?: (key: string, model?: string) => Promise<MonitorProbeResultDto>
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

	const monitorHistory = $derived.by(() => {
		const current = editing
		return current ? (monitors[current.key]?.history ?? []) : []
	})

	async function handleProbeNow(): Promise<void> {
		if (probing) return
		probing = true
		probeResult = null
		probeError = null
		try {
			if (editing && onprobe) {
				probeResult = await onprobe(editing.key, testModel.trim() || undefined)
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
		<Field.Description class="text-xs" for="channel-test-model">{t('relay.channels.form.test_model_desc')}</Field.Description>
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
					{probing ? t('relay.channels.form.testing_model') : t('relay.channels.form.test_model_btn')}
				</Button>
			{/if}
		</div>
		{#if probeResult}
			<p class="text-xs {probeResult.ok ? 'text-emerald-500' : 'text-destructive'}">
				{probeResult.ok
					? formatKey('relay.channels.form.test_result_ok', { latency: probeResult.latency_ms, model: probeResult.model })
					: formatKey('relay.channels.form.test_result_fail', { latency: probeResult.latency_ms, error: probeResult.error_msg })}
			</p>
		{:else if probeError}
			<p class="text-destructive text-xs">{probeError}</p>
		{/if}
	</Field.Field>
	<Field.Field>
		<Field.Description class="text-xs" for="channel-remark">{t('relay.channels.form.remark_desc')}</Field.Description>
		<Input id="channel-remark" bind:value={remark} />
	</Field.Field>
	{#if editing}
		<div class="space-y-1.5 pt-2">
			<p class="text-muted-foreground text-xs font-medium">{t('relay.channels.form.monitor_title')}</p>
			{#if monitorHistory.length === 0}
				<p class="text-muted-foreground text-xs">{t('relay.channels.form.monitor_empty')}</p>
			{:else}
				<div class="max-h-36 space-y-1 overflow-y-auto rounded-md border border-border/60 p-2">
					{#each monitorHistory.slice(0, 10) as item (item.id)}
						<div class="flex items-center justify-between gap-2 text-xs">
							<div class="flex min-w-0 items-center gap-1.5">
								<Badge variant={item.ok ? 'outline' : 'destructive'} class="px-1.5 py-0 text-[0.65rem]">
									{item.ok ? 'OK' : 'ERR'}
								</Badge>
								<span class="truncate">{item.model || '—'}</span>
								{#if item.message}<span class="text-destructive truncate">{item.message}</span>{/if}
							</div>
							<span class="text-muted-foreground shrink-0 tabular-nums">{item.latency_ms} ms</span>
						</div>
					{/each}
				</div>
			{/if}
		</div>
	{/if}
</FormPanel>