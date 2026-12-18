<script lang="ts">
	// 预设页（#presets:<kind>）：按种类管理可复用的文本与结构化配置预设。
	// 卡片只作展示，点击卡片或用新建按钮打开 FormDialog 抽屉编辑。
	import { router } from '$router/router.svelte.js'
	import { FormDialog } from '$kit/form-dialog/index.js'
	import { FormPanel } from '$kit/form-panel/index.js'
	import * as Field from '$kit/field/index.js'
	import { Input } from '$kit/input/index.js'
	import { Textarea } from '$kit/textarea/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { Button } from '$kit/button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { SummaryChip } from '$kit/summary-chip/index.js'
	import { Skeleton, SkeletonScope } from '$kit/skeleton/index.js'
	import { Alert, AlertDescription } from '$kit/alert/index.js'
	import * as Empty from '$kit/empty/index.js'
	import { MasonryLayout, MasonryItem } from '$kit/masonry/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { PresetDto } from '$api'
	import { PRESET_KINDS, presetKind } from './kinks.js'
	import { PresetsStore } from './hooks.svelte.js'
	import PresetCard from './preset_card.svelte'

	function kindFromHash(hash: string): string {
		const prefix = '#presets:'
		const kind = hash.startsWith(prefix) ? hash.slice(prefix.length) : ''
		return presetKind(kind) ? kind : PRESET_KINDS[0].kind
	}

	const store = new PresetsStore()
	const activeKind = $derived(kindFromHash(router.activeHash))
	let query = $state('')
	let notice = $state<string | null>(null)
	let error = $state<string | null>(null)

	// FormDialog 编辑状态：editorKey 为 null 表示新建。
	let editorOpen = $state(false)
	let editorKey = $state<string | null>(null)
	let editorName = $state('')
	let editorBody = $state('')
	let busy = $state(false)

	const activePresetKind = $derived(presetKind(activeKind) ?? PRESET_KINDS[0])

	const filtered = $derived.by(() => {
		const q = query.trim().toLowerCase()
		if (!q) return store.items
		return store.items.filter(
			(row) => row.name.toLowerCase().includes(q) || row.body.toLowerCase().includes(q),
		)
	})

	// 预设种类随 hash 变化；store.load 用序号丢弃过期响应。
	$effect(() => void store.load(activeKind))

	function openCreate(): void {
		editorKey = null
		editorName = ''
		editorBody = ''
		error = null
		notice = null
		editorOpen = true
	}

	function openEdit(row: PresetDto): void {
		editorKey = row.key
		editorName = row.name
		editorBody = row.body
		error = null
		notice = null
		editorOpen = true
	}

	async function save(): Promise<void> {
		const name = editorName.trim()
		if (!name) {
			error = t('relay.presets.name_required')
			return
		}
		busy = true
		error = null
		try {
			if (editorKey) {
				await store.update(editorKey, { name, body: editorBody })
				notice = t('relay.presets.notice.saved')
			} else {
				await store.create({
					kind: activeKind,
					name,
					body: editorBody,
					format: activePresetKind.format,
				})
				notice = t('relay.presets.notice.created')
			}
			editorOpen = false
		} catch (cause) {
			error = cause instanceof Error ? cause.message : String(cause)
		} finally {
			busy = false
		}
	}

	async function removeEditing(): Promise<void> {
		const key = editorKey
		if (!key) return
		busy = true
		error = null
		try {
			await store.remove(key)
			notice = t('relay.presets.notice.deleted')
			editorOpen = false
			editorKey = null
		} catch (cause) {
			error = cause instanceof Error ? cause.message : String(cause)
		} finally {
			busy = false
		}
	}
</script>

<SkeletonScope loading={store.loading}>
<div class="space-y-4">
	<!-- 头部行：标题 + 描述 + 种类统计 | 搜索 | 创建 -->
	<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
		<div class="contents">
			<h1 class="order-1 text-2xl font-semibold tracking-tight">{t('relay.presets.title')}</h1>
			<div class="order-3 basis-full flex flex-wrap items-center gap-3 text-sm">
				<p class="text-muted-foreground">{t('relay.presets.description')}</p>
				<span class="flex items-center gap-3 text-xs">
					<SummaryChip type={t(activePresetKind.labelKey)} value={store.items.length} />
				</span>
			</div>
		</div>
		<div class="order-2 flex items-center gap-2">
			<div class="relative">
				<Icon
					name="search"
					size={14}
					class="text-muted-foreground pointer-events-none absolute start-2.5 top-1/2 -translate-y-1/2"
				/>
				<Input
					class="h-8 ps-8"
					wrapperClass="w-56"
					placeholder={t('relay.presets.search')}
					bind:value={query}
					aria-label={t('relay.presets.search')}
				/>
			</div>
			<Button size="sm" onclick={openCreate}>
				<Icon name="plus" size={14} />
				{t('relay.presets.create')}
			</Button>
		</div>
	</div>

	{#if notice}
		<Alert>
			<Icon name="check" size={16} />
			<AlertDescription>{notice}</AlertDescription>
		</Alert>
	{/if}

	{#if error && !editorOpen}
		<Alert variant="destructive">
			<Icon name="alert-circle" size={16} />
			<AlertDescription>{error}</AlertDescription>
		</Alert>
	{/if}

	<!-- 主体分支：空状态 -> 骨架屏 -> 卡片瀑布流 -->
	{#if !store.loading && filtered.length === 0}
		<Empty.Root class="border">
			<Empty.Header>
				<Empty.Title class="text-sm">{t('relay.presets.empty')}</Empty.Title>
				<Empty.Description class="text-xs">{t('relay.presets.empty_hint')}</Empty.Description>
			</Empty.Header>
		</Empty.Root>
	{:else}
		{#if store.loading}
			<MasonryLayout>
				{#each { length: 4 } as _, index (index)}
					<MasonryItem>
						<Skeleton class="h-40 w-full rounded-xl" />
					</MasonryItem>
				{/each}
			</MasonryLayout>
		{:else}
			<MasonryLayout>
				{#each filtered as row (row.key)}
					<MasonryItem>
						<PresetCard {row} onedit={openEdit} />
					</MasonryItem>
				{/each}
			</MasonryLayout>
		{/if}
	{/if}
</div>
</SkeletonScope>

<!-- 预设编辑抽屉：桌面右侧 Sheet，移动端 DetailPane；保存/关闭在头部右侧 -->
<FormDialog
	bind:open={editorOpen}
	title="{editorKey ? t('relay.presets.edit_title') : t('relay.presets.create_title')} · {t(activePresetKind.labelKey)}"
	{busy}
	size="lg"
	variant="editor"
	draggable
	onsubmit={save}
	oncancel={() => (editorOpen = false)}
>
	{#snippet headerActions()}
		{#if editorKey}
			<IconButton
				class="text-destructive hover:text-destructive"
				disabled={busy}
				aria-label={t('relay.presets.delete')}
				onclick={() => void removeEditing()}
			>
				<Icon name="trash-2" />
			</IconButton>
		{/if}
	{/snippet}
	<Field.Group class="gap-0">
		<FormPanel id="preset-form" title={t(activePresetKind.labelKey)}>
			<Field.Field>
				<Field.Description class="text-xs" for="preset-name">{t('relay.presets.name_desc')}</Field.Description>
				<Input id="preset-name" bind:value={editorName} />
			</Field.Field>
			<Field.Field>
				<Field.Description class="text-xs" for="preset-body">
					{t(`relay.presets.body_desc.${activePresetKind.format}`)}
				</Field.Description>
				<Textarea
					id="preset-body"
					rows={8}
					class={activePresetKind.format === 'text' ? '' : 'font-mono text-xs'}
					bind:value={editorBody}
				/>
			</Field.Field>
			{#if error}
				<p class="text-destructive text-xs">{error}</p>
			{/if}
		</FormPanel>
	</Field.Group>
</FormDialog>
