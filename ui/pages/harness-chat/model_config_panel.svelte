<script lang="ts">
	// 模型配置面板：按渠道分组，渠道与模型各自只有一个配置面板（互斥）。
	// 渠道面板复用渠道编辑的协议/连接/请求头组件；模型面板一行一个字段。
	// 同一份内容既进 Web 的 Sheet，也进移动端的详情面板，因此自身不带外壳。
	import { onMount } from 'svelte'
	import { fade } from 'svelte/transition'
	import { Badge } from '$kit/badge/index.js'
	import { Button } from '$kit/button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { Input } from '$kit/input/index.js'
	import { EditorField, MultiSelectEditor } from '$kit/form/index.js'
	import { ProtocolSelect } from '$kit/protocol-select/index.js'
	import { ConnectionFields } from '$kit/connection-fields/index.js'
	import MotionSwap from '$shell/motion_swap.svelte'
	import { Skeleton } from '$kit/skeleton/index.js'
	import { animatePageBlocks } from '$shell/page_block_entrance.js'
	import { HeadersEditor, type HeaderRow } from '$kit/headers-editor/index.js'
	import { fetchChannelModels, harnessSaveChannel, listHeaderPresets } from '$api'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { harnessModelState } from './model_state.svelte.js'
	import ChannelIcon from './channel_icon.svelte'
	import { channelIconFor, channelIdForIcon, resolveChannelPreset } from './channel_icons.js'
	import { IconPicker } from '$kit/icon-picker/index.js'
	import { NO_LOGO, type IconSelection } from '$ui/icon/index.js'
	import type { HarnessChannelView, HarnessModelView, HeaderPresetDto, ThinkingLevel } from '$api'
	import { contextLabel, sortEfforts, thinkingLevels } from './view_model.js'

	// 下拉选项与静态常量：上下文/输出/能力/effort 档位。
	const effortLevels: ThinkingLevel[] = thinkingLevels.filter((level) => level !== 'off')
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

	// 面板互斥目标与渠道草稿的类型定义。
	type PanelTarget =
		| { kind: 'channel'; channelKey: string }
		| { kind: 'model'; channelKey: string; model: string }
		| null

	type ChannelDraft = {
		name: string
		icon: string
		base_url: string
		api_key: string
		channel_type: string
		headerRows: HeaderRow[]
		selectedPresetKey: string
	}

	// 状态：当前打开的面板、各渠道草稿、请求头预设、模型草稿。
	let activePanel = $state<PanelTarget>(null)
	let channelDrafts = $state<Record<string, ChannelDraft>>({})
	let headerPresets = $state<HeaderPresetDto[]>([])
	let draft = $state({
		context_window: 128000,
		output_max: 0,
		efforts: ['low'] as ThinkingLevel[],
		capabilities: ['text'] as string[],
	})
	let contextChoice = $state<string[]>([])
	let outputChoice = $state<string[]>([])
	/// 渠道图标的当前选择：按渠道键从草稿的稳定设置键派生出选择器要的 icon 名。
	/// 选择器只做受控展示，选中后由 `onselect` 改草稿，派生值随之更新，
	/// 因此不会出现「父级不知道、选择器还停在旧值」的分叉。
	const channelIconSelections = $derived(
		Object.fromEntries(
			Object.entries(channelDrafts).map(([key, draft]) => [
				key,
				{ category: 'llm' as const, name: channelIconFor(draft.icon, 0) } satisfies IconSelection,
			]),
		) as Record<string, IconSelection>,
	)

	// 请求进行中标记与按渠道的错误提示。
	let busy = $state<string | null>(null)
	let notice = $state<Record<string, string>>({})

	// 「新建渠道」的临时视图；channelEntries 把它拼进列表一并渲染。
	let newChannel = $state<HarnessChannelView | null>(null)
	const channelEntries = $derived(
		newChannel ? [...harnessModelState.channels, newChannel] : harnessModelState.channels,
	)

	// 生命周期：首次挂载时加载渠道数据与请求头预设。
	onMount(() => {
		void harnessModelState.ensureLoaded()
		listHeaderPresets()
			.then((presets) => (headerPresets = presets))
			.catch(() => (headerPresets = []))
	})


	// 派生状态同步：把多选组件的单选值与草稿字段双向对齐。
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


	// 事件处理：面板开关、渠道/模型草稿的增删改与保存、模型拉取。
	/** 小面板第二行：上下文、能力、effort 上下界。 */
	function modelDescription(model: HarnessModelView): string {
		const parts = [contextLabel(model.context_window)]
		if (model.supports_text) parts.push('text')
		if (model.supports_vision) parts.push('image')
		if (model.efforts.length > 0) {
			const sorted = sortEfforts(model.efforts)
			parts.push(sorted.length === 1 ? sorted[0] : `${sorted[0]} · ${sorted[sorted.length - 1]}`)
		}
		return parts.join(' · ')
	}

	function headersToRows(value: unknown): HeaderRow[] {
		if (!value || typeof value !== 'object' || Array.isArray(value)) return []
		return Object.entries(value as Record<string, unknown>)
			.filter(([, entry]) => typeof entry === 'string')
			.map(([name, entry]) => ({ name, value: entry as string }))
	}

	function rowsToHeaders(rows: HeaderRow[]): Record<string, string> {
		return Object.fromEntries(
			rows.filter((row) => row.name.trim()).map((row) => [row.name.trim(), row.value]),
		)
	}

	function openChannel(channel: HarnessChannelView): void {
		if (newChannel && newChannel.key !== channel.key) discardNewChannel()
		activePanel = { kind: 'channel', channelKey: channel.key }
		if (!channelDrafts[channel.key]) {
			channelDrafts = {
				...channelDrafts,
				[channel.key]: {
					name: channel.name,
					icon: channel.icon,
					base_url: channel.base_url,
					api_key: '',
					channel_type: channel.channel_type,
					headerRows: headersToRows(channel.headers),
					selectedPresetKey: '__none__',
				},
			}
		}
	}

	function toggleChannelPanel(channel: HarnessChannelView): void {
		if (activePanel?.kind === 'channel' && activePanel.channelKey === channel.key) {
			activePanel = null
			return
		}
		openChannel(channel)
	}

	function discardNewChannel(): void {
		if (!newChannel) return
		const key = newChannel.key
		newChannel = null
		channelDrafts = Object.fromEntries(Object.entries(channelDrafts).filter(([entryKey]) => entryKey !== key))
	}

	function startNewChannel(): void {
		discardNewChannel()
		const key = `harness:${crypto.randomUUID().slice(0, 8)}`
		newChannel = {
			key,
			name: '',
			// 新渠道默认「不设置图标」，与图标选择器的第一项保持一致。
			icon: NO_LOGO,
			base_url: '',
			models: [],
			key_count: 0,
			headers: null,
			channel_type: 'openai',
		}
		channelDrafts = {
			...channelDrafts,
			[key]: {
				name: '',
				icon: NO_LOGO,
				base_url: '',
				api_key: '',
				channel_type: 'openai',
				headerRows: [],
				selectedPresetKey: '__none__',
			},
		}
		activePanel = { kind: 'channel', channelKey: key }
	}

	function cancelChannel(channel: HarnessChannelView): void {
		if (newChannel?.key === channel.key) discardNewChannel()
		activePanel = null
	}

	function startEdit(channel: HarnessChannelView, model: HarnessModelView): void {
		if (newChannel) discardNewChannel()
		if (
			activePanel?.kind === 'model' &&
			activePanel.channelKey === channel.key &&
			activePanel.model === model.model
		) {
			activePanel = null
			return
		}
		activePanel = { kind: 'model', channelKey: channel.key, model: model.model }
		draft = {
			context_window: model.context_window,
			output_max: model.output_max,
			efforts: model.efforts.length > 0 ? [...model.efforts] : ['low'],
			capabilities: [
				...(model.supports_text ? ['text'] : []),
				...(model.supports_vision ? ['vision'] : []),
			],
		}
		if (draft.capabilities.length === 0) draft.capabilities = ['text']
		contextChoice = [
			contextOptions.find((option) => option.value === String(model.context_window))?.value ?? 'custom',
		]
		outputChoice = [
			outputOptions.find((option) => option.value === String(model.output_max))?.value ?? 'custom',
		]
	}

	async function saveModel(target: { channelKey: string; model: string }): Promise<void> {
		busy = `${target.channelKey}:${target.model}`
		notice = { ...notice, [target.channelKey]: '' }
		try {
			await harnessModelState.save({
				channel_key: target.channelKey,
				model: target.model,
				context_window: draft.context_window,
				output_max: draft.output_max,
				efforts: draft.efforts,
				supports_text: draft.capabilities.includes('text'),
				supports_vision: draft.capabilities.includes('vision'),
			})
			activePanel = null
		} catch (error) {
			notice = {
				...notice,
				[target.channelKey]: error instanceof Error ? error.message : String(error),
			}
		} finally {
			busy = null
		}
	}

	async function saveChannel(channel: HarnessChannelView): Promise<void> {
		const value = channelDrafts[channel.key]
		if (!value) return
		busy = channel.key
		notice = { ...notice, [channel.key]: '' }
		try {
			const keys = value.api_key
				.split(/[\s,]+/)
				.map((key) => key.trim())
				.filter(Boolean)
			await harnessSaveChannel({
				channel_key: channel.key,
				name: value.name,
				base_url: value.base_url,
				channel_type: value.channel_type,
				headers: rowsToHeaders(value.headerRows),
				icon: value.icon,
				...(keys.length > 0 ? { keys } : {}),
			})
			if (newChannel?.key === channel.key) newChannel = null
			channelDrafts = {
				...channelDrafts,
				[channel.key]: { ...value, api_key: '' },
			}
			await harnessModelState.refresh()
			activePanel = null
		} catch (error) {
			notice = { ...notice, [channel.key]: error instanceof Error ? error.message : String(error) }
		} finally {
			busy = null
		}
	}

	async function fetchModels(channel: HarnessChannelView): Promise<void> {
		busy = channel.key
		notice = { ...notice, [channel.key]: '' }
		try {
			const fetched = await fetchChannelModels({ channel_key: channel.key })
			if (fetched.length === 0) {
				notice = { ...notice, [channel.key]: t('harness.models.config.fetch_empty') }
				return
			}
			const known = new Set(channel.models.map((model) => model.model))
			for (const id of fetched) {
				if (known.has(id)) continue
				await harnessModelState.save({
					channel_key: channel.key,
					model: id,
					context_window: 128000,
					output_max: 0,
					efforts: ['low'],
					supports_text: true,
					supports_vision: false,
				})
			}
			await harnessModelState.refresh()
		} catch (error) {
			notice = {
				...notice,
				[channel.key]: error instanceof Error ? error.message : t('harness.models.config.fetch_failed'),
			}
		} finally {
			busy = null
		}
	}

	function isSelected(channel: HarnessChannelView, model: HarnessModelView): boolean {
		return (
			harnessModelState.selected.channel_key === channel.key &&
			harnessModelState.selected.model === model.model
		)
	}

	// 内容就绪后按页面的前进队列依次入场；骨架阶段不播放。
	let container = $state<HTMLElement | null>(null)

	$effect(() => {
		const root = container
		if (!root || harnessModelState.loading || !harnessModelState.loaded) return
		const cleanup = animatePageBlocks(root, { stagger: 40, duration: 360, distance: 14 })
		return () => cleanup()
	})
</script>

<!-- 加载中：先渲染三块渠道骨架，避免布局跳动。 -->
{#if harnessModelState.loading && !harnessModelState.loaded}
	<div class="flex flex-col gap-4" aria-busy="true">
		{#each [0, 1, 2] as item (item)}
			<div class="rounded-xl border border-border/70 bg-card/30 p-3">
				<div class="flex items-center gap-3">
					<Skeleton class="size-9 shrink-0 rounded-lg" />
					<div class="flex min-w-0 flex-1 flex-col gap-2">
						<Skeleton class="h-3 w-32" />
						<Skeleton class="h-2.5 w-56 max-w-full" />
					</div>
				</div>
				<div class="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
					{#each [0, 1, 2] as card (card)}
						<Skeleton class="h-11 rounded-lg" />
					{/each}
				</div>
			</div>
		{/each}
	</div>
{:else}
<!-- 内容就绪：逐渠道卡片渲染，容器引用供入场动画使用。 -->
<div bind:this={container} class="flex flex-col gap-4 text-sm [&_[data-slot=field-description]]:text-xs [&_[data-slot=field-description]]:!mt-0">


	{#each channelEntries as channel, channelIndex (channel.key)}
		{@const channelOpen = activePanel?.kind === 'channel' && activePanel.channelKey === channel.key}
		{@const channelDraft = channelDrafts[channel.key]}
		<section class="overflow-hidden rounded-xl border border-border/80 bg-card/40">
			<!-- 渠道行：图标固定一列；名称与模型数量同行，URL 单独一行；整行可展开/折叠 -->
			{#if channel.key !== newChannel?.key}
			<div class="flex items-center gap-2 px-3 py-2.5">
				<button
					type="button"
					class="flex min-w-0 flex-1 items-center gap-3 text-left"
					aria-expanded={channelOpen}
					onclick={() => toggleChannelPanel(channel)}
				>
					<span class="grid size-9 shrink-0 place-items-center rounded-lg border border-border/70 bg-background text-muted-foreground">
						<ChannelIcon preset={resolveChannelPreset(channel.icon, channelIndex)} class="text-[0.55rem]" />
					</span>
					<span class="flex min-w-0 flex-1 flex-col gap-0.5">
						<span class="flex min-w-0 items-center gap-1.5">
							<span class="truncate text-sm font-medium">{channel.name}</span>
							<Badge variant="secondary" class="shrink-0 text-[0.58rem]">
								{formatKey('harness.models.config.model_count', { count: channel.models.length })}
							</Badge>
						</span>
						<span class="truncate font-mono text-[0.62rem] text-muted-foreground">{channel.base_url}</span>
					</span>
				</button>
				<span class="grid size-7 shrink-0 place-items-center text-muted-foreground" aria-hidden="true">
					<Icon name={channelOpen ? 'chevron-up' : 'chevron-down'} size={14} />
				</span>
			</div>
			{/if}

			{#if channelOpen && channelDraft}
				<MotionSwap token={channel.key} preset="rise" duration={240} distance={6} class="flex flex-col gap-4 border-t border-border/60 bg-muted/10 px-3 py-3">
					<EditorField description={t('relay.channels.form.name_desc')}>
						<Input bind:value={channelDraft.name} placeholder="openai-main" />
					</EditorField>
					<EditorField description={t('relay.channels.form.type_desc')}>
						<ProtocolSelect bind:value={channelDraft.channel_type} />
					</EditorField>
					<EditorField description={t('harness.models.config.icon')}>
						<!-- 与别名页同一个图标选择器：搜索、分类筛选、三行滚动网格。
						     value 由草稿派生，选中后把图标名换回渠道稳定键落库。 -->
						<IconPicker
							value={channelIconSelections[channel.key]}
							category="llm"
							onselect={(selection) => (channelDraft.icon = channelIdForIcon(selection.name))}
						/>
					</EditorField>
					<ConnectionFields
						bind:baseUrl={channelDraft.base_url}
						bind:keys={channelDraft.api_key}
						editing={channel.key_count > 0}
					/>
					<HeadersEditor
						presets={headerPresets}
						bind:rows={channelDraft.headerRows}
						bind:selectedPresetKey={channelDraft.selectedPresetKey}
						hint={t('relay.channels.form.headers_hint')}
					/>
					{#if notice[channel.key]}
						<p class="truncate text-[0.62rem] text-destructive">{notice[channel.key]}</p>
					{/if}
					<div class="flex items-center justify-end gap-2">
						<Button
							variant="outline"
							size="sm"
							class="h-7 px-2 text-[0.68rem]"
							disabled={busy !== null}
							onclick={() => void fetchModels(channel)}
						>
							{t('harness.models.config.fetch')}
						</Button>
						<Button variant="ghost" size="sm" class="h-7 px-2 text-[0.68rem]" onclick={() => cancelChannel(channel)}>
							{t('harness.models.config.cancel')}
						</Button>
						<Button
							size="sm"
							class="h-7 px-2.5 text-[0.68rem]"
							disabled={busy !== null}
							onclick={() => void saveChannel(channel)}
						>
							{t('harness.models.config.save_channel')}
						</Button>
					</div>
				</MotionSwap>
			{/if}

			<!-- 模型小面板：两行（名称 / 能力描述），点击展开独占配置 -->
			<div class="grid grid-cols-2 gap-2 border-t border-border/60 p-2.5 sm:grid-cols-3">
				{#each channel.models as model (model.model)}
					{@const modelOpen =
						activePanel?.kind === 'model' &&
						activePanel.channelKey === channel.key &&
						activePanel.model === model.model}
					<button
						type="button"
						class="flex min-w-0 flex-col items-start gap-1 rounded-lg border px-2.5 py-2 text-left transition-colors {modelOpen
							? 'border-foreground/25 bg-accent/60'
							: 'border-border/70 bg-background/30 hover:bg-accent/30'}"
						aria-expanded={modelOpen}
						onclick={() => startEdit(channel, model)}
					>
						<span class="flex w-full min-w-0 items-center gap-1.5">
							{#if isSelected(channel, model)}
								<span class="size-1.5 shrink-0 rounded-full bg-success"></span>
							{/if}
							<span class="truncate font-mono text-[0.7rem] font-medium">{model.alias || model.model}</span>
						</span>
						<span class="w-full truncate text-[0.6rem] text-muted-foreground">
							{modelDescription(model)}
						</span>
					</button>

					{#if modelOpen}
						<MotionSwap token={model.model} preset="rise" duration={220} distance={5} class="col-span-full flex flex-col gap-4 rounded-lg border border-border/60 bg-muted/20 p-2.5">
							<EditorField description={t('harness.models.config.context_window')}>
								<div class="flex flex-col gap-2">
									<MultiSelectEditor options={contextOptions} bind:value={contextChoice} />
									{#if contextChoice[0] === 'custom'}
										<div transition:fade={{ duration: 160 }}>
											<Input type="number" min={0} bind:value={draft.context_window} class="h-8 text-xs" />
										</div>
									{/if}
								</div>
							</EditorField>
							<EditorField description={t('harness.models.config.output_limit')}>
								<div class="flex flex-col gap-2">
									<MultiSelectEditor options={outputOptions} bind:value={outputChoice} />
									{#if outputChoice[0] === 'custom'}
										<div transition:fade={{ duration: 160 }}>
											<Input type="number" min={0} bind:value={draft.output_max} class="h-8 text-xs" />
										</div>
									{/if}
								</div>
							</EditorField>
							<EditorField description={t('harness.models.config.effort')}>
								<div class="flex items-start gap-2">
									<div class="min-w-0 flex-1">
										<MultiSelectEditor options={effortOptions} bind:value={draft.efforts} />
									</div>
									<button
										type="button"
										class="h-8 shrink-0 rounded-lg border border-dashed border-line-default px-2.5 text-xs font-medium text-muted-foreground hover:border-line-hover hover:text-foreground"
										onclick={() => (draft.efforts = draft.efforts.length === effortLevels.length ? [draft.efforts[0] ?? effortLevels[0]] : [...effortLevels])}
									>
										{t('harness.models.config.select_all')}
									</button>
								</div>
							</EditorField>
							<EditorField description={t('harness.models.config.capability')}>
								<div class="flex items-start gap-2">
									<div class="min-w-0 flex-1">
										<MultiSelectEditor options={capabilityOptions} bind:value={draft.capabilities} />
									</div>
									<button
										type="button"
										class="h-8 shrink-0 rounded-lg border border-dashed border-line-default px-2.5 text-xs font-medium text-muted-foreground hover:border-line-hover hover:text-foreground"
										onclick={() => (draft.capabilities = draft.capabilities.length === capabilityOptions.length ? [draft.capabilities[0] ?? capabilityOptions[0].value] : capabilityOptions.map((option) => option.value))}
									>
										{t('harness.models.config.select_all')}
									</button>
								</div>
							</EditorField>
							{#if notice[channel.key]}
								<p class="truncate text-[0.62rem] text-destructive">{notice[channel.key]}</p>
							{/if}
							<div class="flex items-center justify-end gap-2">
								<Button variant="ghost" size="sm" class="h-7 px-2 text-[0.68rem]" onclick={() => (activePanel = null)}>
									{t('harness.models.config.cancel')}
								</Button>
								<Button
									size="sm"
									class="h-7 px-2.5 text-[0.68rem]"
									disabled={busy !== null}
									onclick={() => void saveModel({ channelKey: channel.key, model: model.model })}
								>
									{t('harness.models.config.save')}
								</Button>
							</div>
						</MotionSwap>
					{/if}
				{/each}
			</div>
		</section>
	{/each}

	<!-- 追加渠道：虚线大按钮，新建进行中时禁用。 -->
	<button
		type="button"
		class="border-line-default text-muted-foreground hover:border-primary hover:text-primary flex min-h-24 items-center justify-center rounded-xl border border-dashed transition-colors focus-visible:border-line-focus focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:pointer-events-none disabled:opacity-50"
		aria-label={t('harness.models.config.add_channel')}
		title={t('harness.models.config.add_channel')}
		onclick={startNewChannel}
		disabled={newChannel !== null}
	>
		<Icon name="plus" size={28} />
	</button>
</div>
{/if}
