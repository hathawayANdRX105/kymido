<script lang="ts">
	// 渠道创建/编辑弹窗（组合式外壳）：本文件只保留弹窗级状态与提交语义——
	// 打开/关闭、代次栅栏、渠道行快照、提交体组装；四个分区各自拆成
	// 同目录子组件（basic / models / headers / advanced），各自持有本地交互状态。
	// - 纯上游配置与可观测视图：无权重、分组映射与启用开关；
	// - 支持协议选择、Base URL、多密钥逐行导入、自定义请求头/UA 预设、
	//   上游模型拉取、模型测活与探活历史展示。
	import { FormDialog } from '$kit/form-dialog/index.js'
	import * as Field from '$kit/field/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { channelModelAlias, channelModelUpstream, listProbePromptPresets, type HeaderPresetDto, type MonitorProbeDraftRequest, type MonitorProbeResultDto, type ProbePromptPresetDto, type ChannelCreateRequest, type ChannelUpdateRequest } from '$api'
	import type { ModelAliasDto } from '$api'
	import ChannelBasicPanel from './channel_basic_panel.svelte'
	import ChannelModelsPanel from './channel_models_panel.svelte'
	import ChannelHeadersPanel from './channel_headers_panel.svelte'
	import type { HeaderRow } from '$kit/headers-editor/index.js'
	import ChannelAdvancedPanel from './channel_advanced_panel.svelte'
	import { configFromEntry, defaultModelConfig, type ModelConfig } from './model_config.js'
	import { sameKeySet, splitKeys } from '$helper/key_list.js'
	import { matchHeaderPreset } from '$helper/preset_headers.js'
	import { channelAliasesForRoute, type ChannelRow } from './view_model.js'

	let {
		headerPresets = [],
		probePromptPresets = [],
		channelNames = [],
		aliases = null,
		onsubmit,
		onprobe,
		onprobedraft,
	}: {
		headerPresets?: HeaderPresetDto[]
		/** 测活提示词预设；抽屉调用方传入，缺省时面板自行拉取。 */
		probePromptPresets?: ProbePromptPresetDto[]
		/** 已有渠道名：新建时推导名冲突则自增编号。 */
		channelNames?: string[]
		aliases?: ModelAliasDto[] | null
		onsubmit: (
			key: string | null,
			body: ChannelCreateRequest | ChannelUpdateRequest,
		) => Promise<void>
		onprobe?: (key: string, model?: string, prompt?: string) => Promise<MonitorProbeResultDto>
		onprobedraft?: (body: MonitorProbeDraftRequest) => Promise<MonitorProbeResultDto>
	} = $props()

	// 调用方未传时的兑底拉取：仅浏览器环境（测试环境无 window，不发请求）。
	let fallbackProbePrompts = $state.raw<ProbePromptPresetDto[]>([])
	let probePromptLoaded = false
	async function ensureProbePrompts(): Promise<void> {
		if (probePromptLoaded || typeof window === 'undefined') return
		probePromptLoaded = true
		try {
			fallbackProbePrompts = await listProbePromptPresets()
		} catch {
			// 预设接口不可用时保持空列表，面板显示「先去预设新建」。
		}
	}
	const effectiveProbePrompts = $derived(
		probePromptPresets.length > 0 ? probePromptPresets : fallbackProbePrompts,
	)

	let generation = 0
	let open = $state(false)
	let editing: ChannelRow | null = $state(null)
	let name = $state('')
	let channelType = $state('openai')
	let baseUrl = $state('')
	let keys = $state('')
	// 打开时的密钥快照：没变（含新增/删除后又改回原样）就不提交 keys；
	// 提交了 keys 就是完整列表（后端按列表整体替换），空数组也能真正删光。
	let initialKeys = $state('')
	let selectedModels = $state<string[]>([])
	// 每个模型自己的参数草稿（上下文 / 输出 / 推理强度 / 输入类型），随模型一起提交到渠道的 models JSON。
	let modelConfigs = $state<Record<string, ModelConfig>>({})
	let originalModels = $state<{ alias: string; upstream: string }[]>([])
	let testModel = $state('')
	let remark = $state('')
	let headerRows = $state<HeaderRow[]>([])
	let selectedPresetKey = $state('__none__')
	let busy = $state(false)
	let error = $state<string | null>(null)

	const title = $derived(
		editing ? t('relay.channels.dialog.edit_title') : t('relay.channels.dialog.create_title'),
	)


	// 测活输入框的下拉候选：当前渠道已选模型。
	const modelOptions = $derived(selectedModels.map((id) => ({ label: id, value: id })))
	function aliasesForChannel(channel: ChannelRow | null, aliasRows: ModelAliasDto[] | null) {
		if (!channel || !aliasRows) return null
		return channelAliasesForRoute(channel.key, channel.raw.models, aliasRows)
	}

	const routeAliases = $derived(aliasesForChannel(editing, aliases))

	// 提交用的 settings 载荷：保留未识别字段，只按当前请求头行重写 headers。
	const settingsPayload = $derived.by(() => {
		const base: Record<string, unknown> =
			editing?.raw.settings &&
			typeof editing.raw.settings === 'object' &&
			!Array.isArray(editing.raw.settings)
				? { ...(editing.raw.settings as Record<string, unknown>) }
				: {}
		const headersObj: Record<string, string> = {}
		for (const row of headerRows) {
			const k = row.name.trim()
			if (k) headersObj[k] = row.value
		}
		if (Object.keys(headersObj).length > 0) {
			base.headers = headersObj
		} else {
			delete base.headers
		}
		return Object.keys(base).length > 0 ? base : undefined
	})

	// 打开时用渠道行快照填充全部字段；再次打开视为一次全新会话。
	export function show(channel: ChannelRow | null = null): void {
		generation += 1
		editing = channel
		name = channel?.name ?? ''
		channelType = channel?.channelType ?? 'openai'
		baseUrl = channel?.baseUrl ?? ''
		keys = (channel?.raw.keys ?? []).join('\n')
		initialKeys = keys
		selectedModels = channel?.models ?? []
		const loadedConfigs: Record<string, ModelConfig> = {}
		for (const entry of channel?.raw.models ?? []) {
			const alias = channelModelAlias(entry)
			if (alias) loadedConfigs[alias] = configFromEntry(entry)
		}
		modelConfigs = loadedConfigs
		originalModels = (channel?.raw.models ?? [])
			.map((entry) => ({
				alias: channelModelAlias(entry),
				upstream: channelModelUpstream(entry) || channelModelAlias(entry),
			}))
			.filter((entry) => entry.alias !== '')
		testModel = channel?.testModel ?? ''
		remark = channel?.remark ?? ''
		headerRows = extractSettingsHeaders(channel?.raw.settings)
		selectedPresetKey = matchHeaderPreset(headerPresets, headerRows) ?? '__none__'
		busy = false
		error = null
		open = true
		void ensureProbePrompts()
	}

	function setOpen(value: boolean): void {
		if (value !== open) generation += 1
		open = value
		if (!value) busy = false
	}

	function extractSettingsHeaders(settings: unknown): HeaderRow[] {
		if (!settings || typeof settings !== 'object' || Array.isArray(settings)) return []
		const rawHeaders = (settings as Record<string, unknown>).headers
		if (!rawHeaders || typeof rawHeaders !== 'object' || Array.isArray(rawHeaders)) return []
		return Object.entries(rawHeaders as Record<string, unknown>)
			.filter(([, val]) => typeof val === 'string')
			.map(([k, v]) => ({ name: k, value: String(v) }))
	}

	// 密钥列表的切分/集合比较复用共享 helper（与连接面板同一规则）。
	// 子面板的 chip 增删通过 onkeyschange 回写这里（跨层比 $bindable 更可靠）。
	function onKeysChange(next: string): void {
		keys = next
	}

	async function submit(): Promise<void> {
		if (!open || busy) return
		const channel = editing
		const requestGeneration = generation
		if (!name.trim()) {
			error = t('relay.channels.form.name_required')
			return
		}
		if (!baseUrl.trim()) {
			error = t('relay.channels.form.base_url_required')
			return
		}
		const keyList = splitKeys(keys)
		if ((!channel || channel.keyCount === 0) && keyList.length === 0) {
			error = t('relay.channels.form.keys_required')
			return
		}
		// 密钥集合没变就不带 keys 字段（后端留空 = 保留已存密钥）。
		const sameKeys = sameKeySet(keyList, splitKeys(initialKeys))
// 勾选模型沿用原表的 alias=upstream 映射；未映射的新模型 upstream 落为自身。
		// 模型参数（上下文 / 输出 / 推理强度 / 输入类型）逐模型保存在 models 条目里。
		const payloadModels = selectedModels.map((alias) => {
			const config = modelConfigs[alias] ?? defaultModelConfig()
			return {
				alias,
				upstream: originalModels.find((original) => original.alias === alias)?.upstream ?? alias,
				context_window: config.context_window,
				output_max: config.output_max,
				efforts: config.efforts,
				capabilities: config.capabilities,
			}
		})
		const settings = settingsPayload

		busy = true
		error = null
		try {
			if (channel) {
				const body: ChannelUpdateRequest = {
					name: name.trim(),
					channel_type: channelType,
					base_url: baseUrl.trim(),
					models: payloadModels,
					test_model: testModel.trim(),
					remark: remark.trim(),
					settings: settings ?? {},
				}
				// 密钥集合变化时提交完整列表（空数组 = 删光）；没变就不带 keys。
				if (!sameKeys) body.keys = keyList
				await onsubmit(channel.key, body)
			} else {
					const body: ChannelCreateRequest = {
						name: name.trim(),
						channel_type: channelType,
						base_url: baseUrl.trim(),
						keys: keyList,
					models: payloadModels,
					test_model: testModel.trim() || null,
					remark: remark.trim(),
					...(settings ? { settings } : {}),
				}
				await onsubmit(null, body)
			}
			if (requestGeneration === generation) open = false
		} catch (cause) {
			if (requestGeneration === generation) error = cause instanceof Error ? cause.message : String(cause)
		} finally {
			if (requestGeneration === generation) busy = false
		}
	}
</script>

<FormDialog
	bind:open={() => open, setOpen}
	{title}
	submitLabel={editing ? t('relay.common.save') : t('relay.common.create')}
	{busy}
	size="lg"
	variant="editor"
	onsubmit={submit}
	oncancel={() => setOpen(false)}
>
	<Field.Group class="gap-0">
		<ChannelBasicPanel
			bind:name
			bind:channelType
			bind:baseUrl
			bind:keys
			editing={editing !== null}
			existingNames={channelNames}
			onkeyschange={onKeysChange}
		/>
		<ChannelModelsPanel
			bind:selectedModels
			bind:modelConfigs
			{editing}
			{channelType}
			{baseUrl}
			{keys}
			{routeAliases}
			settings={settingsPayload}
		/>
		<ChannelHeadersPanel bind:rows={headerRows} bind:selectedPresetKey {headerPresets} />
		<ChannelAdvancedPanel
			bind:testModel
			{modelOptions}
			{editing}
			probePromptPresets={effectiveProbePrompts}
			{onprobe}
			{onprobedraft}
			{channelType}
			{baseUrl}
			{keys}
			settings={settingsPayload}
		/>
		{#if error}<p class="text-destructive px-4 py-3 text-xs">{error}</p>{/if}
	</Field.Group>
</FormDialog>