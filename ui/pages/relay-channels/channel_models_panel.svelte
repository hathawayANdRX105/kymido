<script lang="ts">
	// 渠道弹窗「调度模型」分区：模型卡片网格，点卡片展开模型参数面板
	// （上下文窗口 / 单次最多输出 / 推理强度 / 输入类型——目前只有 UI，字段尚未接后端），
	// 以及获取/全删/清理三个操作。上游拉取状态与展开态都在本组件。
	import { FormPanel } from '$kit/form-panel/index.js'
	import { CopyButton } from '$kit/action-icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { Input } from '$kit/input/index.js'
	import { Button } from '$kit/button/index.js'
	import { Alert, AlertDescription } from '$kit/alert/index.js'
	import { EditorField, MultiSelectEditor } from '$kit/form/index.js'
	import { cn } from '$helper/utils.js'
	import { t } from '$i18n/index.svelte.js'
	import { errorMessage, fetchChannelModels, type ModelAliasDto } from '$api'
	import MotionSwap from '$shell/motion_swap.svelte'

	let {
		selectedModels = $bindable([]),
		editing = null,
		channelType = 'openai',
		baseUrl = '',
		keys = '',
		settings,
		missingModels = null,
		routeAliases = null,
	}: {
		selectedModels?: string[]
		editing?: ChannelEditingRef | null
		channelType?: string
		baseUrl?: string
		keys?: string
		/** 发送给上游拉取接口的设置载荷（含自定义请求头）。 */
		settings?: Record<string, unknown>
		/** 外部指定的缺失模型集合；为 null 时用组件内拉取结果判断。 */
		missingModels?: string[] | null
		routeAliases?: Pick<ModelAliasDto, 'key' | 'name'>[] | null
	} = $props()

	/** 父弹窗当前编辑的渠道（可能为 null=新建）。 */
	type ChannelEditingRef = {
		key: string
		keyCount: number
	}

	let fetchedModels = $state<string[]>([])
	let hasFetchedModels = $state(false)
	let fetchingModels = $state(false)
	let fetchError = $state<string | null>(null)
	// 展开态的模型 id：仅被点击的那一个展开，其余保持收起。
	let expandedModel = $state<string | null>(null)

	// ── 模型参数面板的选项与草稿（仅 UI 展示，暂不接后端字段） ──
	const effortLevels = ['low', 'medium', 'high', 'xhigh', 'max', 'ultra']
	const effortOptions = effortLevels.map((level) => ({ label: level, value: level }))
	const capabilityOptions = [
		{ label: t('harness.models.config.text'), value: 'text' },
		{ label: t('harness.models.config.vision'), value: 'vision' },
	]
	const contextOptions = [64000, 128000, 256000, 262000, 500000, 1000000, 1020000].map((value) => ({
		label: `${value / 1000}k`.replace('1000k', '1m').replace('1020k', '1.02m'),
		value: String(value),
	}))
	contextOptions.push({ label: t('harness.models.config.custom'), value: 'custom' })
	const outputOptions = [1000, 2000, 3620, 4000, 8000, 16000, 32000].map((value) => ({
		label: `${Number((value / 1000).toFixed(2))}k`,
		value: String(value),
	}))
	outputOptions.push({ label: t('harness.models.config.custom'), value: 'custom' })

	let draft = $state({
		context_window: 128000,
		output_max: 0,
		efforts: ['low'] as string[],
		capabilities: ['text'] as string[],
	})
	let contextChoice = $state<string[]>(['128000'])
	let outputChoice = $state<string[]>(['custom'])

	// 上下文/输出是单值：多选组件只保留最后点中的一项；全取消时回到自定义。
	$effect(() => {
		if (contextChoice.length > 1) contextChoice = [contextChoice[contextChoice.length - 1]]
		else if (contextChoice.length === 0) contextChoice = ['custom']
	})
	$effect(() => {
		const choice = contextChoice[0]
		if (!choice || choice === 'custom') return
		draft.context_window = Number(choice)
	})
	$effect(() => {
		if (outputChoice.length > 1) outputChoice = [outputChoice[outputChoice.length - 1]]
		else if (outputChoice.length === 0) outputChoice = ['custom']
	})
	$effect(() => {
		const choice = outputChoice[0]
		if (!choice || choice === 'custom') return
		draft.output_max = Number(choice)
	})
	// effort 与能力至少各留一项。
	$effect(() => {
		if (draft.efforts.length === 0) draft.efforts = ['low']
	})
	$effect(() => {
		if (draft.capabilities.length === 0) draft.capabilities = ['text']
	})

	/** 卡片第二行摘要：上下文 · 能力 · 推理强度范围。 */
	function modelSummary(): string {
		const context =
			draft.context_window >= 1000000
				? `${Number((draft.context_window / 1000000).toFixed(2))}m`
				: `${Math.round(draft.context_window / 1000)}k`
		const parts = [context]
		if (draft.capabilities.includes('text')) parts.push('text')
		if (draft.capabilities.includes('vision')) parts.push('image')
		if (draft.efforts.length > 0) {
			const first = draft.efforts[0]
			const last = draft.efforts[draft.efforts.length - 1]
			parts.push(first === last ? first : `${first} · ${last}`)
		}
		return parts.join(' · ')
	}

	function isMissingFromUpstream(id: string): boolean {
		if (missingModels !== null) return missingModels.includes(id)
		return hasFetchedModels && !fetchedModels.includes(id)
	}
	function missingModelCount(): number {
		if (missingModels !== null) return missingModels.length
		if (!hasFetchedModels) return 0
		return selectedModels.filter((id) => !fetchedModels.includes(id)).length
	}

	function toggleModel(id: string): void {
		expandedModel = expandedModel === id ? null : id
	}

	function removeModel(id: string): void {
		selectedModels = selectedModels.filter((item) => item !== id)
		if (expandedModel === id) expandedModel = null
	}
	function removeAllModels(): void {
		selectedModels = []
		expandedModel = null
	}
	function cleanupMissingModels(): void {
		if (!hasFetchedModels) return
		const removed = selectedModels.filter((id) => !fetchedModels.includes(id))
		selectedModels = selectedModels.filter((id) => fetchedModels.includes(id))
		if (expandedModel !== null && removed.includes(expandedModel)) expandedModel = null
	}

	// 密钥按行解析（与基本信息分区同一规则）。
	function splitKeys(value: string): string[] {
		return [...new Set(value.split('\n').map((entry) => entry.trim()).filter(Boolean))]
	}

	async function handleFetchModels(): Promise<void> {
		if (fetchingModels) return
		fetchError = null
		const trimmedBase = baseUrl.trim()
		if (!trimmedBase) {
			fetchError = t('relay.channels.form.base_url_required')
			return
		}
		const firstKey = splitKeys(keys)[0] ?? ''
		if (!editing && !firstKey) {
			fetchError = t('relay.channels.form.keys_required')
			return
		}
		fetchingModels = true
		try {
			const upstream = await fetchChannelModels({
				channel_key: editing?.key,
				channel_type: channelType,
				base_url: trimmedBase,
				api_key: firstKey || undefined,
				settings,
			})
			fetchedModels = upstream
			hasFetchedModels = true
			const next = [...selectedModels]
			for (const id of upstream) {
				if (!next.includes(id)) next.push(id)
			}
			selectedModels = next
			if (upstream.length === 0) {
				fetchError = t('relay.channels.form.fetch_models_empty')
			}
		} catch (cause) {
			fetchError = errorMessage(cause)
		} finally {
			fetchingModels = false
		}
	}
</script>

<FormPanel
	id="channel-models-section"
	title={t('relay.channels.form.models')}
>
	<div class="flex flex-wrap items-center gap-2">
		<p class="text-muted-foreground text-xs">{t('relay.channels.form.models_route_note')}</p>
		{#each routeAliases ?? [] as alias (alias.key)}
			<Button href={`#aliases?edit=${encodeURIComponent(alias.key)}`} variant="outline" size="sm">
				<Icon name="route" size={14} />
				{alias.name}
			</Button>
		{/each}
	</div>
	<div class="flex flex-col gap-2">
		{#if selectedModels.length === 0}
			<p class="text-muted-foreground text-xs">{t('relay.channels.form.models_empty')}</p>
		{:else}
			<div class="grid grid-cols-2 gap-2 sm:grid-cols-3" aria-label={t('relay.channels.form.models')}>
				{#each selectedModels as modelId (modelId)}
					{@const missing = isMissingFromUpstream(modelId)}
					{@const expanded = expandedModel === modelId}
					<button
						type="button"
						data-model={modelId}
						class={cn(
							'grid min-w-0 content-start gap-1 rounded-lg border px-2.5 py-2 text-left transition-colors',
							expanded
								? 'border-foreground/25 bg-accent/60'
								: 'border-border/70 bg-background/30 hover:bg-accent/30',
							missing ? 'border-[color:var(--chart-3)]' : '',
						)}
						aria-expanded={expanded}
						aria-label={t('relay.channels.form.model_actions_toggle')}
						title={t('relay.channels.form.model_actions_toggle')}
						onclick={() => toggleModel(modelId)}
					>
						<span class="truncate font-mono text-[0.7rem] font-medium">{modelId}</span>
						<span class="w-full truncate text-[0.6rem] text-muted-foreground">{modelSummary()}</span>
					</button>

					{#if expanded}
						<MotionSwap token={modelId} preset="rise" duration={220} distance={5} class="col-span-full grid gap-2 rounded-lg border border-border/60 bg-muted/20 p-2">
							<div class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2">
								<span class="truncate font-mono text-xs font-medium">{modelId}</span>
								<span role="group" aria-label={t('relay.channels.form.model_actions')} class="grid grid-flow-col auto-cols-max items-center gap-1 justify-self-end">
									<CopyButton
										oncopy={() => navigator.clipboard.writeText(modelId)}
										size="icon-xs" class="text-muted-foreground"
										iconSize={13}
										label={t('relay.channels.form.model_copy_hint')}
										copiedLabel={t('relay.channels.form.model_copied')}
									/>
									<IconButton
										type="button"
										size="sm"
										class="text-muted-foreground hover:text-destructive"
										aria-label={t('relay.channels.form.model_remove')}
										onclick={() => removeModel(modelId)}
									>
										<Icon name="trash-2" size={13} />
									</IconButton>
								</span>
							</div>
							<EditorField description={t('harness.models.config.context_window')}>
								<div class="flex flex-col gap-2">
									<MultiSelectEditor options={contextOptions} bind:value={contextChoice} size="sm" buttonClass="min-h-0 px-2 py-1" />
									{#if contextChoice[0] === 'custom'}
										<Input type="number" min={0} bind:value={draft.context_window} class="h-8 text-xs" />
									{/if}
								</div>
							</EditorField>
							<EditorField description={t('harness.models.config.output_limit')}>
								<div class="flex flex-col gap-2">
									<MultiSelectEditor options={outputOptions} bind:value={outputChoice} size="sm" buttonClass="min-h-0 px-2 py-1" />
									{#if outputChoice[0] === 'custom'}
										<Input type="number" min={0} bind:value={draft.output_max} class="h-8 text-xs" />
									{/if}
								</div>
							</EditorField>
							<EditorField description={t('harness.models.config.effort')}>
								<div class="flex items-start gap-2">
									<div class="min-w-0 flex-1">
										<MultiSelectEditor options={effortOptions} bind:value={draft.efforts} size="sm" buttonClass="min-h-0 px-2 py-1" />
									</div>
									<button
										type="button"
										class="h-8 shrink-0 rounded-lg border border-dashed border-line-default px-2 text-xs font-medium text-muted-foreground hover:border-line-hover hover:text-foreground"
										onclick={() => (draft.efforts = draft.efforts.length === effortLevels.length ? [draft.efforts[0] ?? effortLevels[0]] : [...effortLevels])}
									>
										{t('harness.models.config.select_all')}
									</button>
								</div>
							</EditorField>
							<EditorField description={t('harness.models.config.capability')}>
								<div class="flex items-start gap-2">
									<div class="min-w-0 flex-1">
										<MultiSelectEditor options={capabilityOptions} bind:value={draft.capabilities} size="sm" buttonClass="min-h-0 px-2 py-1" />
									</div>
									<button
										type="button"
										class="h-8 shrink-0 rounded-lg border border-dashed border-line-default px-2 text-xs font-medium text-muted-foreground hover:border-line-hover hover:text-foreground"
										onclick={() => (draft.capabilities = draft.capabilities.length === capabilityOptions.length ? [draft.capabilities[0] ?? capabilityOptions[0].value] : capabilityOptions.map((option) => option.value))}
									>
										{t('harness.models.config.select_all')}
									</button>
								</div>
							</EditorField>
							<div class="flex items-center justify-end gap-2">
								<Button variant="ghost" size="sm" class="h-7 px-2 text-[0.68rem]" onclick={() => (expandedModel = null)}>
									{t('harness.models.config.cancel')}
								</Button>
								<Button size="sm" class="h-7 px-2.5 text-[0.68rem]" onclick={() => (expandedModel = null)}>
									{t('harness.models.config.save')}
								</Button>
							</div>
						</MotionSwap>
					{/if}
				{/each}
			</div>
		{/if}
		<div class="grid grid-flow-col auto-cols-max justify-end gap-2" role="group" aria-label={t('relay.channels.form.model_actions')}>
			<Button
				type="button"
				variant="outline"
				size="sm"
				aria-label={fetchingModels ? t('relay.channels.form.fetching_models') : t('relay.channels.form.fetch_models')}
				disabled={fetchingModels}
				onclick={handleFetchModels}
			>
				<Icon name="refresh-cw" size={14} />
				{fetchingModels ? t('relay.channels.form.fetching_models') : t('relay.channels.form.fetch_models')}
			</Button>
			<Button
				type="button"
				variant="outline"
				size="sm"
				aria-label={t('relay.channels.form.models_delete_all')}
				disabled={selectedModels.length === 0}
				onclick={removeAllModels}
			>
				<Icon name="trash-2" size={14} />
				{t('relay.channels.form.models_delete_all')}
			</Button>
			<Button
				type="button"
				variant="outline"
				size="sm"
				aria-label={t('relay.channels.form.models_cleanup')}
				disabled={missingModelCount() === 0}
				onclick={cleanupMissingModels}
			>
				<Icon name="eraser" size={14} />
				{t('relay.channels.form.models_cleanup')}
			</Button>
		</div>
		{#if fetchError}
			<div class="flex justify-center">
				<Alert variant="destructive" class="w-fit max-w-full items-center gap-2 px-3 py-2 text-xs">
					<Icon name="alert-circle" size={14} />
					<AlertDescription>{fetchError}</AlertDescription>
				</Alert>
			</div>
		{/if}
	</div>
</FormPanel>
