<script lang="ts">
	// PresetsSheet —— 预设的独立下拉抽屉：按种类管理可复用的文本与结构化配置。
	// 入口在导航菜单（nav_menu）；与模型配置抽屉互不相干。
	// 头部复用 DrawerHeader（种类即 tab，右侧「新建」；无标题、无关闭按钮），
	// 卡片点击或「新建」打开 FormDialog 编辑（桌面右侧 Sheet、移动端 DetailPane）。
	import * as Sheet from '$kit/sheet/index.js'
	import { SHEET_BOTTOM_HEIGHT } from '$kit/sheet/index.js'
	import { DrawerHeader } from '$kit/drawer-header/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { FormDialog } from '$kit/form-dialog/index.js'
	import { FormPanel } from '$kit/form-panel/index.js'
	import * as Field from '$kit/field/index.js'
	import { Input } from '$kit/input/index.js'
	import { Textarea } from '$kit/textarea/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { PresetDto } from '$api'
	import { PRESET_KINDS, presetKind } from './kinks.js'
	import { PresetsStore } from './hooks.svelte.js'
	import PresetCard from './preset_card.svelte'
	import { presetsMenu } from './presets_menu.svelte.js'
	import { useDetail } from '$shell/detail.svelte.js'

	const store = new PresetsStore()
	let kindId = $state<string>(PRESET_KINDS[0].kind)
	// 抽屉打开或切换种类时加载；过期响应由 store 的序号丢弃。
	$effect(() => {
		if (!presetsMenu.open) return
		void store.load(kindId)
	})
	const activeKind = $derived(presetKind(kindId) ?? PRESET_KINDS[0])

	// FormDialog 编辑状态：editorKey 为 null 表示新建。
	let editorOpen = $state(false)
	let editorKey = $state<string | null>(null)
	let name = $state('')
	let body = $state('')
	let busy = $state(false)
	let error = $state<string | null>(null)

	function openCreate(): void {
		editorKey = null
		name = ''
		body = ''
		error = null
		editorOpen = true
	}

	function openEdit(row: PresetDto): void {
		editorKey = row.key
		name = row.name
		body = row.body
		error = null
		editorOpen = true
	}

	async function save(): Promise<void> {
		const trimmed = name.trim()
		if (!trimmed) {
			error = t('relay.presets.name_required')
			return
		}
		busy = true
		error = null
		try {
			if (editorKey) {
				await store.update(editorKey, { name: trimmed, body })
			} else {
				await store.create({ kind: kindId, name: trimmed, body, format: activeKind.format })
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
			editorOpen = false
			editorKey = null
		} catch (cause) {
			error = cause instanceof Error ? cause.message : String(cause)
		} finally {
			busy = false
		}
	}
	// 移动端 FormDialog 走 DetailPane（z-30，在 .mobile-stage 内），抽屉是 body 上的 z-50；
	// 编辑时必须收起抽屉，否则编辑面板被盖住——与模型抽屉同样的 open/detail 交接。
	function tryUseDetail() {
		try {
			return useDetail()
		} catch {
			return null
		}
	}
	const detail = tryUseDetail()
	const detailOpen = $derived(detail?.open ?? false)
	function setSheetOpen(value: boolean): void {
		if (detailOpen && !value) return
		presetsMenu.open = value
	}
</script>

<Sheet.Root bind:open={() => presetsMenu.open && !detailOpen, setSheetOpen}>
	<Sheet.Content side="bottom" showCloseButton={false} bottomHeight={SHEET_BOTTOM_HEIGHT} grabber={false} class="gap-0 p-0">
		<Sheet.Title class="sr-only">{t('relay.presets.title')}</Sheet.Title>
		<DrawerHeader
			tabs={PRESET_KINDS.map((kind) => ({ id: kind.kind, label: t(kind.labelKey) }))}
			activeId={kindId}
			onselect={(id) => (kindId = id)}
			ariaLabel={t('relay.presets.title')}
			close={() => (presetsMenu.open = false)}
		>
			{#snippet actions()}
				<button
					type="button"
					class="grid size-7 place-items-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
					aria-label={t('relay.presets.create')}
					title={t('relay.presets.create')}
					onclick={openCreate}
				>
					<Icon name="plus" size={15} />
				</button>
			{/snippet}
		</DrawerHeader>
		<div class="min-h-0 overflow-y-auto px-4 py-2">
			{#if store.error}
				<p class="py-2 text-xs text-destructive" role="alert">{store.error}</p>
			{:else}
				<div class="grid grid-cols-2 gap-2 py-2 sm:grid-cols-3">
					{#each store.items as row (row.key)}
						<PresetCard {row} onedit={openEdit} />
					{:else}
						{#if !store.loading}
							<p class="px-1 py-4 text-xs text-muted-foreground">{t('relay.presets.empty')}</p>
						{/if}
					{/each}
				</div>
			{/if}
		</div>
	</Sheet.Content>
</Sheet.Root>

<!-- 预设编辑抽屉：桌面右侧 Sheet，移动端 DetailPane；删除在头部右侧。 -->
<FormDialog
	bind:open={editorOpen}
	title="{editorKey ? t('relay.presets.edit_title') : t('relay.presets.create_title')} · {t(activeKind.labelKey)}"
	{busy}
	size="lg"
	variant="editor"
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
		<FormPanel id="preset-form" title={t(activeKind.labelKey)}>
			<Field.Field>
				<Field.Description class="text-xs" for="preset-name">{t('relay.presets.name_desc')}</Field.Description>
				<Input id="preset-name" bind:value={name} />
			</Field.Field>
			<Field.Field>
				<Field.Description class="text-xs" for="preset-body">
					{t(`relay.presets.body_desc.${activeKind.format}`)}
				</Field.Description>
				<Textarea
					id="preset-body"
					rows={8}
					class={activeKind.format === 'text' ? '' : 'font-mono text-xs'}
					bind:value={body}
				/>
			</Field.Field>
			{#if error}
				<p class="text-destructive text-xs">{error}</p>
			{/if}
		</FormPanel>
	</Field.Group>
</FormDialog>
