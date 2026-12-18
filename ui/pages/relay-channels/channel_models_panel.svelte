<script lang="ts">
	// 渠道弹窗「调度模型」分区：统一区块展示所有模型 chip（缺失上游标黄），
	// ghost 名称单点展开（svelte/motion 弹簧揭晓图标 + FLIP 位移），
	// 以及获取/全删/清理三个操作。上游拉取状态与弹簧生命周期都在本组件。
	import { tick } from 'svelte'
	import { Spring } from 'svelte/motion'
	import { FormPanel } from '$kit/form-panel/index.js'
	import { CopyButton } from '$kit/action-icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { Button } from '$kit/button/index.js'
	import { Alert, AlertDescription } from '$kit/alert/index.js'
	import * as Field from '$kit/field/index.js'
	import { cn } from '$helper/utils.js'
	import { t } from '$i18n/index.svelte.js'
	import { errorMessage, fetchChannelModels, type ModelAliasDto } from '$api'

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

	function isMissingFromUpstream(id: string): boolean {
		if (missingModels !== null) return missingModels.includes(id)
		return hasFetchedModels && !fetchedModels.includes(id)
	}
	function missingModelCount(): number {
		if (missingModels !== null) return missingModels.length
		if (!hasFetchedModels) return 0
		return selectedModels.filter((id) => !fetchedModels.includes(id)).length
	}

	// svelte/motion 弹簧驱动展开区域；每个模型独立一条弹簧，
	// 展开/收起互不抢同一进度，避免行边界处双双重排闪烁。
	const expandSprings = new Map<string, Spring<number>>()
	function expandSpringFor(id: string): Spring<number> {
		let spring = expandSprings.get(id)
		if (!spring) {
			spring = new Spring(0, { stiffness: 0.16, damping: 0.32 })
			expandSprings.set(id, spring)
		}
		return spring
	}
	// FLIP 位移弹簧：布局瞬时落地后，用弹簧把每个 chip 从旧位置推到新位置，
	// 既保留「展开把后续 chip 挤到下一行」的观感，又没有逐帧重排闪烁。
	const flipSprings = new Map<string, Spring<{ x: number; y: number }>>()
	function flipSpringFor(id: string): Spring<{ x: number; y: number }> {
		let spring = flipSprings.get(id)
		if (!spring) {
			spring = new Spring({ x: 0, y: 0 }, { stiffness: 0.18, damping: 0.32 })
			flipSprings.set(id, spring)
		}
		return spring
	}
	function chipRects(): Map<string, DOMRect> {
		const rects = new Map<string, DOMRect>()
		if (typeof document === 'undefined') return rects
		const pills = document.querySelectorAll('#channel-models-section [role="listitem"]')
		pills.forEach((pill) => {
			const id = pill.getAttribute('data-model')
			if (id) rects.set(id, pill.getBoundingClientRect())
		})
		return rects
	}

	// 切换展开目标：布局瞬时落地，FLIP 弹簧把各 chip 从旧位移动到新位。
	async function toggleModelActions(id: string): Promise<void> {
		const before = chipRects()
		const nextExpanded = expandedModel === id ? null : id
		expandedModel = nextExpanded
		expandSpringFor(id).set(nextExpanded === id ? 1 : 0)
		await tick()
		const after = chipRects()
		after.forEach((rect, chipId) => {
			const previous = before.get(chipId)
			if (!previous) return
			const dx = previous.left - rect.left
			const dy = previous.top - rect.top
			if (dx === 0 && dy === 0) return
			const flip = flipSpringFor(chipId)
			flip.set({ x: dx, y: dy }, { instant: true })
			flip.set({ x: 0, y: 0 })
		})
	}

	// 批量移除时同步回收每个模型的弹簧，避免 Map 与动画循环泄漏。
	function releaseModelSprings(removed: string[]): void {
		for (const id of removed) {
			expandSprings.delete(id)
			flipSprings.delete(id)
			if (expandedModel === id) expandedModel = null
		}
	}
	function removeModel(id: string): void {
		selectedModels = selectedModels.filter((item) => item !== id)
		releaseModelSprings([id])
	}
	function removeAllModels(): void {
		releaseModelSprings(selectedModels)
		selectedModels = []
	}
	function cleanupMissingModels(): void {
		if (!hasFetchedModels) return
		const removed = selectedModels.filter((id) => !fetchedModels.includes(id))
		releaseModelSprings(removed)
		selectedModels = selectedModels.filter((id) => fetchedModels.includes(id))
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
			<div
				class="flex flex-wrap items-center gap-1.5"
				role="list"
				aria-label={t('relay.channels.form.models')}
			>
				{#each selectedModels as modelId (modelId)}
					{@const missing = isMissingFromUpstream(modelId)}
					{@const expanded = expandedModel === modelId}
					{@const pop = expandSpringFor(modelId)}
					{@const flip = flipSpringFor(modelId)}
					<div
						role="listitem"
						data-model={modelId}
						class={cn(
							'inline-flex max-w-full items-center rounded-lg border bg-muted/30 transition-colors hover:bg-muted/60',
							missing ? 'border-[color:var(--chart-3)]' : 'border-border',
						)}
						style={`transform: translate(${flip.current.x}px, ${flip.current.y}px)`}
					>
						<Button
							type="button"
							variant="ghost"
							size="sm"
							class={cn(
								'h-7 min-w-0 rounded-lg bg-transparent px-2 font-mono text-xs hover:bg-transparent aria-expanded:bg-transparent',
							)}
							aria-expanded={expanded}
							aria-label={t('relay.channels.form.model_actions_toggle')}
							title={t('relay.channels.form.model_actions_toggle')}
							onclick={() => toggleModelActions(modelId)}
						>
							<span class="truncate">{modelId}</span>
						</Button>
						<!-- 图标槽位宽度瞬时落地（内容宽度），位移由 FLIP 弹簧补动画；
							展开不逐帧改宽度，行边界不闪烁。 -->
						<span
							role="group"
							aria-label={t('relay.channels.form.model_actions')}
							class="flex w-12 shrink-0 items-center overflow-hidden"
						>
							<span
								class={cn('flex items-center', !expanded && 'pointer-events-none')}
								style="opacity: {pop.current}; transform: translateX({(1 - pop.current) * 8}px);"
							>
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
						</span>
					</div>
				{/each}
			</div>
		{/if}
		<div class="flex flex-nowrap items-center justify-end gap-2" role="group" aria-label={t('relay.channels.form.model_actions')}>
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