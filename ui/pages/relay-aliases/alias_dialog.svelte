<script lang="ts">
	// 别名编辑：基础信息与别名持有的分层路由。
	import { FormDialog } from '$kit/form-dialog/index.js'
	import { FormPanel } from '$kit/form-panel/index.js'
	import { SwitchEditor } from '$kit/form/index.js'
	import * as Field from '$kit/field/index.js'
	import { Input } from '$kit/input/index.js'
	import { Textarea } from '$kit/textarea/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { IconPicker } from '$kit/icon-picker/index.js'
	import type { IconSelection } from '$ui/icon/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { AliasUpdateRequest, AliasRouting, ChannelDto } from '$api'
	import AliasRoutingPanel from './alias_routing_panel.svelte'
	import { initialRouting, routingIsValid } from './routing_model.js'
	import PresetPicker from '$ui/pages/presets/preset_picker.svelte'
	import type { AliasRow } from './view_model.js'

	// Props：页面注入保存/删除回调与可选渠道列表（供路由面板）。
let {
		onsubmit,
		ondelete,
		channels = [],
	}: {
		onsubmit: (key: string, body: AliasUpdateRequest) => Promise<void>
		ondelete?: (alias: AliasRow) => void
		channels?: ChannelDto[]
	} = $props()

	// 弹窗状态：generation 单调递增，用于丢弃过期异步结果；
	// originalRouting 保存打开时的路由快照，供差异比较。
let generation = 0
let open = $state(false)
let target: AliasRow | null = $state(null)
let name = $state('')
let description = $state('')
let iconSelection = $state<IconSelection | null>(null)
let enabled = $state(true)
let busy = $state(false)
let error = $state<string | null>(null)
let routing = $state<AliasRouting>(initialRouting('', []))
let originalRouting = ''

	// 打开弹窗：以行数据回填；无路由时按当前渠道生成默认路由。
	export function show(alias: AliasRow): void {
		generation += 1
		target = alias
		name = alias.name
		description = alias.description ?? ''
		iconSelection = alias.llmIcon ? { category: 'llm', name: alias.llmIcon } : null
		enabled = alias.enabled
		routing = alias.routing ? structuredClone(alias.routing) : initialRouting(alias.name, channels)
		originalRouting = JSON.stringify(routing)
		busy = false
		error = null
		open = true
	}

	// 受控开合：状态变化时递增 generation，使进行中的请求失效。
	function setOpen(value: boolean): void {
		if (value !== open) generation += 1
		open = value
		if (!value) busy = false
	}

	// 提交：仅把有差异的字段放进请求体；路由有改动时先过
	// routingIsValid 校验；无差异时直接关闭。
	async function submit(): Promise<void> {
		const alias = target
		if (!open || busy || !alias) return
		const requestGeneration = generation
		if (!name.trim()) {
			error = t('relay.aliases.form.name_required')
			return
		}
		const nextRouting = $state.snapshot(routing)
		const routingChanged = JSON.stringify(nextRouting) !== originalRouting
		if (routingChanged && !routingIsValid(routing)) {
			error = t('relay.aliases.routing.invalid')
			return
		}
		const body: AliasUpdateRequest = {}
		if (name.trim() !== alias.name) body.name = name.trim()
		const nextDescription = description.trim()
		if (nextDescription !== (alias.description ?? '')) body.description = nextDescription
		const nextIcon = iconSelection?.category === 'llm' ? iconSelection.name : null
		if (nextIcon !== alias.llmIcon) body.llm_icon = nextIcon
		if (enabled !== alias.enabled) body.status = enabled ? 1 : 0
		if (routingChanged) body.routing = nextRouting

		if (Object.keys(body).length === 0) {
			open = false
			return
		}

		busy = true
		error = null
		try {
			await onsubmit(alias.key, body)
			if (requestGeneration === generation) open = false
		} catch (cause) {
			if (requestGeneration === generation) error = cause instanceof Error ? cause.message : String(cause)
		} finally {
			if (requestGeneration === generation) busy = false
		}
	}

	// 删除入口：关闭本弹窗并交页面弹出确认框。
	function requestDelete(): void {
		if (!target || busy) return
		const alias = target
		open = false
		ondelete?.(alias)
	}
</script>

<FormDialog
	bind:open={() => open, setOpen}
	title={t('relay.aliases.dialog.edit_title')}
	{busy}
	size="xl"
	variant="editor"
	draggable
	onsubmit={submit}
	oncancel={() => setOpen(false)}
>
	{#snippet headerActions()}
		<IconButton
			class="text-destructive hover:text-destructive"
			disabled={busy}
			aria-label={t('relay.aliases.dialog.delete_action')}
			onclick={requestDelete}
		>
			<Icon name="trash-2" />
		</IconButton>
	{/snippet}
	<Field.Group class="gap-0">
		<!-- 身份信息：名称、图标与启用状态 -->
		<FormPanel id="alias-identity" title={t('relay.aliases.form.section_identity')}>
			<Field.Field>
				<Field.Description class="text-xs" for="alias-name">{t('relay.aliases.form.name_desc')}</Field.Description>
				<Input id="alias-name" class="font-mono" bind:value={name} />
			</Field.Field>
			<Field.Field>
				<Field.Description class="text-xs" for="alias-description">{t('relay.aliases.form.description_desc')}</Field.Description>
				<Textarea id="alias-description" rows={3} bind:value={description} />
				<PresetPicker
					kind="aliases.description"
					onapply={(preset) => (description = preset.body)}
					saveCurrent={() => description.trim() || null}
				/>
			</Field.Field>
			<Field.Field>
				<Field.Description class="text-xs">{t('relay.aliases.form.icon_desc')}</Field.Description>
				<IconPicker bind:value={iconSelection} category="llm" />
			</Field.Field>
			<SwitchEditor
				id="alias-status"
				label={t('relay.aliases.form.status')}
				bind:checked={enabled}
			/>
		</FormPanel>
		<!-- 分层路由面板（别名持有的渠道/模型路由） -->
		<div class="px-4">
			<PresetPicker
				kind="aliases.routing"
				onapply={(preset) => {
					try {
						routing = JSON.parse(preset.body)
					} catch (cause) {
						error = cause instanceof Error ? cause.message : String(cause)
					}
				}}
				saveCurrent={() => JSON.stringify($state.snapshot(routing))}
			/>
		</div>
		<AliasRoutingPanel bind:routing {channels} aliasName={name} disabled={busy} />

		{#if error}
			<p class="text-destructive text-xs">{error}</p>
		{/if}
	</Field.Group>
</FormDialog>
