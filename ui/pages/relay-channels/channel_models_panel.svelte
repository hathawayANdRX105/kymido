<script lang="ts">
	// 渠道弹窗「调度模型」分区：模型卡片网格，点卡片展开模型参数面板
	// （上下文窗口 / 单次最多输出 / 推理强度 / 输入类型——每个模型各自一份草稿，目前只有 UI，字段尚未接后端），
	// 以及获取/全删/清理三个操作。上游拉取后不自动导入全部模型，而是放进可筛选的上游模型面板逐个点选。
	// 上游拉取状态、筛选关键词与展开态都在本组件。
	import { FormPanel } from '$kit/form-panel/index.js'
	import { CopyButton } from '$kit/action-icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { Icon, LlmIcon } from '$ui/icon/index.js'
	import { Input } from '$kit/input/index.js'
	import { Button } from '$kit/button/index.js'
	import { Alert, AlertDescription } from '$kit/alert/index.js'
	import { EditorField, MultiSelectEditor } from '$kit/form/index.js'
	import { cn } from '$helper/utils.js'
	import { splitKeys } from '$helper/key_list.js'
	import { t } from '$i18n/index.svelte.js'
	import { errorMessage, fetchChannelModels, type ModelAliasDto } from '$api'
	import MotionSwap from '$shell/motion_swap.svelte'
	import { Spinner } from '$ui/icon/animated/spinner/index.js'
	import {
		MODEL_CONTEXT_OPTIONS,
		MODEL_EFFORT_LEVELS,
		MODEL_OUTPUT_OPTIONS,
		isMissingModel,
		keepFetchedModels,
		mergeFetchedModels,
	} from './model_utils.js'
	import {
		applyCapabilities,
		applyContextChoice,
		applyEfforts,
		applyOutputChoice,
		contextOptionLabel,
		defaultModelConfig,
		filterFetchedModels,
		modelConfigSummary,
		outputOptionLabel,
		toggleAllCapabilities as toggleAllCapabilitiesFor,
		toggleAllEfforts as toggleAllEffortsFor,
		toggleFetchedModel as toggleFetchedSelection,
		type ModelConfig,
	} from './model_config.js'
	import { matchLlmIcon } from './icon_rules.js'
	import { iconRulesState } from './icon_rules_state.svelte.js'
	import { onMount } from 'svelte'

	// 图标匹配规则（预设积累）随面板挂载加载一次；SSR/测试环境跳过。
	onMount(() => {
		void iconRulesState.ensureLoaded()
	})

	/** 模型名 → LLM 图标（预设规则优先，内置默认兑底）。 */
	function modelLlmIcon(modelId: string): ReturnType<typeof matchLlmIcon> {
		return matchLlmIcon(null, modelId, iconRulesState.all)
	}

	let {
		selectedModels = $bindable([]),
		modelConfigs = $bindable({}),
		editing = null,
		channelType = 'openai',
		baseUrl = '',
		keys = '',
		settings,
		missingModels = null,
		routeAliases = null,
	}: {
		selectedModels?: string[]
		/** 每个模型自己的参数草稿（上下文 / 输出 / 推理强度 / 输入类型 + 当前选项）。 */
		modelConfigs?: Record<string, ModelConfig>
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
	// 获取模型后的筛选关键词：只过滤上游列表，不影响已选模型。
	let fetchedFilter = $state('')
	// 展开态的模型 id：仅被点击的那一个展开，其余保持收起。
	let expandedModel = $state<string | null>(null)

	// ── 模型参数面板的选项与草稿（仅 UI 展示，暂不接后端字段） ──
	const effortLevels: readonly string[] = MODEL_EFFORT_LEVELS
	const effortOptions = effortLevels.map((level) => ({ label: level, value: level }))
	const capabilityOptions = [
		{ label: t('harness.models.config.text'), value: 'text' },
		{ label: t('harness.models.config.vision'), value: 'vision' },
	]
	const contextOptions = MODEL_CONTEXT_OPTIONS.map((value) => ({
		label: contextOptionLabel(value),
		value: String(value),
	}))
	contextOptions.push({ label: t('harness.models.config.custom'), value: 'custom' })
	const outputOptions = MODEL_OUTPUT_OPTIONS.map((value) => ({
		label: outputOptionLabel(value),
		value: String(value),
	}))
	outputOptions.push({ label: t('harness.models.config.custom'), value: 'custom' })

	// 每个模型各自持有一份参数草稿（上下文 / 输出 / 推理强度 / 输入类型与当前选项），互不共用。
	/** 只读读取模型配置；未展开过的模型返回默认值。 */
	function readConfig(modelId: string): ModelConfig {
		return modelConfigs[modelId] ?? defaultModelConfig()
	}

	/** 写入前确保该模型有自己的独立配置。 */
	function ensureConfig(modelId: string): ModelConfig {
		modelConfigs[modelId] ??= defaultModelConfig()
		return modelConfigs[modelId]
	}

	/** 卡片第二行摘要：上下文 · 能力 · 推理强度范围。 */
	function modelSummary(modelId: string): string {
		return modelConfigSummary(readConfig(modelId))
	}

	/** 上下文选项变更：单选；再次点选当前项时清空（恢复默认样式）。 */
	function setContextChoice(modelId: string, next: string[]): void {
		applyContextChoice(ensureConfig(modelId), next)
	}

	/** 输出上限选项变更：单选；再次点选当前项时清空（恢复默认样式）。 */
	function setOutputChoice(modelId: string, next: string[]): void {
		applyOutputChoice(ensureConfig(modelId), next)
	}

	function setEfforts(modelId: string, next: string[]): void {
		applyEfforts(ensureConfig(modelId), next)
	}

	function setCapabilities(modelId: string, next: string[]): void {
		applyCapabilities(ensureConfig(modelId), next)
	}

	function toggleAllEfforts(modelId: string): void {
		toggleAllEffortsFor(ensureConfig(modelId))
	}

	function toggleAllCapabilities(modelId: string): void {
		toggleAllCapabilitiesFor(ensureConfig(modelId))
	}

	function isMissingFromUpstream(id: string): boolean {
		return isMissingModel(id, missingModels, hasFetchedModels, fetchedModels)
	}
	function missingModelCount(): number {
		if (missingModels !== null) return missingModels.length
		if (!hasFetchedModels) return 0
		return selectedModels.filter((id) => !fetchedModels.includes(id)).length
	}

	function toggleModel(id: string): void {
		if (expandedModel === id) {
			expandedModel = null
			return
		}
		ensureConfig(id)
		expandedModel = id
	}

	function removeModel(id: string): void {
		selectedModels = selectedModels.filter((item) => item !== id)
		delete modelConfigs[id]
		if (expandedModel === id) expandedModel = null
	}
	function removeAllModels(): void {
		selectedModels = []
		modelConfigs = {}
		expandedModel = null
	}
	function cleanupMissingModels(): void {
		if (!hasFetchedModels) return
		const removed = selectedModels.filter((id) => !fetchedModels.includes(id))
		selectedModels = keepFetchedModels(selectedModels, fetchedModels)
		for (const id of removed) delete modelConfigs[id]
		if (expandedModel !== null && removed.includes(expandedModel)) expandedModel = null
	}

	/** 上游列表的可见部分：按名称筛选。 */
	const filteredFetchedModels = $derived(filterFetchedModels(fetchedModels, fetchedFilter))

	/** 添加/移除一个上游模型：已选的点击后移除，未选的点击后加入已选列表。 */
	function toggleFetchedModel(id: string): void {
		if (selectedModels.includes(id)) {
			removeModel(id)
			return
		}
		selectedModels = toggleFetchedSelection(selectedModels, id)
	}

	/** 把筛选后的上游模型全部加入已选列表。 */
	function addFilteredModels(): void {
		selectedModels = mergeFetchedModels(selectedModels, filteredFetchedModels)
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
			// 拉取后不直接导入全部模型：放进筛选面板让用户逐个点选。
			fetchedModels = upstream
			hasFetchedModels = true
			fetchedFilter = ''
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
					{@const config = readConfig(modelId)}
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
						<span class="flex min-w-0 items-center gap-1.5">
							<LlmIcon name={modelLlmIcon(modelId)} size={14} />
							<span class="truncate font-mono text-xs font-medium">{modelId}</span>
						</span>
						<span class="w-full truncate text-xs text-muted-foreground">{modelSummary(modelId)}</span>
					</button>

					{#if expanded}
						<MotionSwap token={modelId} preset="rise" duration={220} distance={5} class="col-span-full grid gap-2 rounded-lg border border-border/60 bg-muted/20 p-2">
							<div class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2">
								<span class="flex min-w-0 items-center gap-1.5">
								<LlmIcon name={modelLlmIcon(modelId)} size={14} />
								<span class="truncate font-mono text-xs font-medium">{modelId}</span>
							</span>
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
									<MultiSelectEditor
										options={contextOptions}
										value={config.contextChoice}
										selectionMode="single"
										size="sm"
										buttonClass="min-h-0 px-2 py-1"
										onvaluechange={(next) => setContextChoice(modelId, next)}
									/>
									{#if config.contextChoice[0] === 'custom'}
										<Input type="number" min={0} bind:value={config.context_window} class="h-8 text-xs" />
									{/if}
								</div>
							</EditorField>
							<EditorField description={t('harness.models.config.output_limit')}>
								<div class="flex flex-col gap-2">
									<MultiSelectEditor
										options={outputOptions}
										value={config.outputChoice}
										selectionMode="single"
										size="sm"
										buttonClass="min-h-0 px-2 py-1"
										onvaluechange={(next) => setOutputChoice(modelId, next)}
									/>
									{#if config.outputChoice[0] === 'custom'}
										<Input type="number" min={0} bind:value={config.output_max} class="h-8 text-xs" />
									{/if}
								</div>
							</EditorField>
							<EditorField description={t('harness.models.config.effort')}>
								<div class="flex items-start gap-2">
									<div class="min-w-0 flex-1">
										<MultiSelectEditor
											options={effortOptions}
											value={config.efforts}
											size="sm"
											buttonClass="min-h-0 px-2 py-1"
											onvaluechange={(next) => setEfforts(modelId, next)}
										/>
									</div>
									<button
										type="button"
										class="h-8 shrink-0 rounded-lg border border-dashed border-line-default px-2 text-xs font-medium text-muted-foreground hover:border-line-hover hover:text-foreground"
										onclick={() => toggleAllEfforts(modelId)}
									>
										{t('harness.models.config.select_all')}
									</button>
								</div>
							</EditorField>
							<EditorField description={t('harness.models.config.capability')}>
								<div class="flex items-start gap-2">
									<div class="min-w-0 flex-1">
										<MultiSelectEditor
											options={capabilityOptions}
											value={config.capabilities}
											size="sm"
											buttonClass="min-h-0 px-2 py-1"
											onvaluechange={(next) => setCapabilities(modelId, next)}
										/>
									</div>
									<button
										type="button"
										class="h-8 shrink-0 rounded-lg border border-dashed border-line-default px-2 text-xs font-medium text-muted-foreground hover:border-line-hover hover:text-foreground"
										onclick={() => toggleAllCapabilities(modelId)}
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
				{#if fetchingModels}
					<Spinner size={14} class="animate-spin" />
				{:else}
					<Icon name="refresh-cw" size={14} />
				{/if}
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
		{#if hasFetchedModels && fetchedModels.length > 0}
			<div class="flex flex-col gap-2 rounded-lg border border-border/60 bg-muted/20 p-2" data-testid="fetched-models-panel">
				<p class="text-[0.68rem] font-medium text-muted-foreground">
					{t('relay.channels.form.fetched_models')}
					<span class="font-mono">({filteredFetchedModels.length}/{fetchedModels.length})</span>
				</p>
				<div class="flex items-center gap-2">
					<Input
						class="h-7 text-xs"
						wrapperClass="min-w-0 flex-1"
						placeholder={t('relay.channels.form.fetched_filter')}
						aria-label={t('relay.channels.form.fetched_filter')}
						bind:value={fetchedFilter}
					/>
					<Button
						type="button"
						variant="outline"
						size="sm"
						class="h-7 shrink-0 px-2 text-[0.68rem]"
						disabled={filteredFetchedModels.length === 0}
						aria-label={t('relay.channels.form.fetched_add_filtered')}
						onclick={addFilteredModels}
					>
						<Icon name="plus" size={12} />
						{t('relay.channels.form.fetched_add_filtered')}
					</Button>
				</div>
				<div class="grid max-h-40 grid-cols-2 gap-1 overflow-y-auto">
					{#each filteredFetchedModels as modelId (modelId)}
						{@const picked = selectedModels.includes(modelId)}
						<button
							type="button"
							class={cn(
								'flex min-w-0 items-center justify-between gap-1 rounded border px-2 py-1 text-left font-mono text-[0.62rem] transition-colors',
								picked
									? 'border-foreground/25 bg-accent/60 text-foreground'
									: 'border-border/70 bg-background/40 text-muted-foreground hover:bg-accent/40',
							)}
							aria-pressed={picked}
							title={modelId}
							onclick={() => toggleFetchedModel(modelId)}
						>
							<span class="flex min-w-0 items-center gap-1">
								<LlmIcon name={modelLlmIcon(modelId)} size={12} />
								<span class="truncate">{modelId}</span>
							</span>
							{#if picked}<Icon name="check" size={12} class="shrink-0" />{/if}
						</button>
					{:else}
						<p class="px-1 py-2 text-xs text-muted-foreground">{t('relay.channels.form.fetched_empty')}</p>
					{/each}
				</div>
			</div>
		{/if}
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
