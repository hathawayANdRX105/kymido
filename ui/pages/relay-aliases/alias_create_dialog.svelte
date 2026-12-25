<script lang="ts">
	// 别名创建对话框——提交新的 /api/models 行。对话框掌管表单
	// 状态与校验；页面掌管写入与成功提示。
	import { FormDialog } from '$kit/form-dialog/index.js'
	import { FormPanel } from '$kit/form-panel/index.js'
	import * as Field from '$kit/field/index.js'
	import { Input } from '$kit/input/index.js'
	import { Textarea } from '$kit/textarea/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { Icon, type IconSelection } from '$ui/icon/index.js'
	import { IconPicker } from '$kit/icon-picker/index.js'
	import * as Select from '$kit/select/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { AliasCreateRequest } from '$api'
	import { isBlankNumericInput, parseNumericInput, type NumericInput } from '$helper/number_input.js'

	// Props：页面注入 onsubmit，写库与成功提示由页面掌管。
	let { onsubmit }: { onsubmit: (body: AliasCreateRequest) => Promise<void> } = $props()

	// 模型类型固定枚举，与后端 model_type 列一致。
	const MODEL_TYPES = ['chat', 'image', 'audio', 'video', 'text', 'embedding']

	// 表单状态：弹窗开合、身份字段、上下文窗口与错误提示。
	let open = $state(false)
	let name = $state('')
	let description = $state('')
	let owner = $state('admin')
	let apiKey = $state('')
	let showApiKey = $state(false)
	let modelType = $state('chat')
	let baseUrl = $state('')
	let contextWindow = $state<NumericInput>('')
	let busy = $state(false)
	let iconSelection = $state<IconSelection | null>(null)
	let error = $state<string | null>(null)

	// 打开弹窗：重置为默认值（每次都是全新创建）。
	export function show(): void {
		name = ''
		description = ''
		iconSelection = null
		owner = 'admin'
		apiKey = ''
		showApiKey = false
		modelType = 'chat'
		baseUrl = ''
		contextWindow = ''
		busy = false
		error = null
		open = true
	}

	// 提交：逐项校验（名称/负责人/API Key/URL/上下文），
	// 全部通过后组装请求交给页面。
	async function submit(): Promise<void> {
		if (!name.trim()) {
			error = t('relay.aliases.form.name_required')
			return
		}
		if (!owner.trim()) {
			error = t('relay.aliases.form.owner_required')
			return
		}
		if (!apiKey.trim()) {
			error = t('relay.aliases.form.api_key_required')
			return
		}
		const url = baseUrl.trim()
		if (url) {
			try {
				const parsed = new URL(url)
				if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
					throw new Error('unsupported protocol')
				}
			} catch {
				error = t('relay.aliases.form.base_url_invalid')
				return
			}
		}
		let parsedContext: number | null = null
		if (!isBlankNumericInput(contextWindow)) {
			parsedContext = parseNumericInput(contextWindow)
			if (parsedContext === null || !Number.isInteger(parsedContext) || parsedContext < 0) {
				error = t('relay.aliases.form.context_invalid')
				return
			}
		}

		const body: AliasCreateRequest = {
			name: name.trim(),
			owner: owner.trim(),
			api_key: apiKey.trim(),
			model_type: modelType,
			base_url: url,
			// 两列在 Postgres 中都是 jsonb NOT NULL。缺字段会被
			// 反序列化为 JSON null，INSERT 会 500；必须为每一列显式
			// 发送空值。
			capabilities: [],
			rating: {},
			context_window: parsedContext,
		}
		const trimmedDescription = description.trim()
		if (trimmedDescription) body.description = trimmedDescription
		if (iconSelection?.category === 'llm') body.llm_icon = iconSelection.name

		busy = true
		error = null
		try {
			await onsubmit(body)
			open = false
		} catch (cause) {
			error = cause instanceof Error ? cause.message : String(cause)
		} finally {
			busy = false
		}
	}
</script>

<FormDialog
	bind:open
	title={t('relay.aliases.dialog.create_title')}
	{busy}
	size="lg"
	variant="editor"
	draggable
	onsubmit={submit}
	oncancel={() => (open = false)}
>
	<Field.Group class="gap-0">
		<!-- 基础信息：别名、图标、负责人、API Key -->
		<FormPanel
			id="alias-create-details"
			title={t('relay.common.section_details')}
		>
			<Field.Field class="gap-1">
				<Field.Description
					class="text-xs"
					for="alias-create-name"
				>
					{t('relay.aliases.form.alias_name_desc')}
				</Field.Description>
				<Input id="alias-create-name" class="font-mono" bind:value={name} />
			</Field.Field>
			<Field.Field class="gap-1">
				<Field.Description
					class="text-xs"
					for="alias-create-description"
				>
					{t('relay.aliases.form.description_desc')}
				</Field.Description>
				<Textarea id="alias-create-description" rows={3} bind:value={description} />
			</Field.Field>
			<Field.Field class="gap-1">
				<Field.Description class="text-xs">{t('relay.aliases.form.icon_desc')}</Field.Description>
				<IconPicker bind:value={iconSelection} category="llm" />
			</Field.Field>
			<Field.Field class="gap-1">
				<Field.Description
					class="text-xs"
					for="alias-create-owner"
				>
					{t('relay.aliases.form.owner_desc')}
				</Field.Description>
				<Input id="alias-create-owner" bind:value={owner} />
			</Field.Field>
			<Field.Field class="gap-1">
				<Field.Description
					class="text-xs"
					for="alias-create-api-key"
				>
					{t('relay.aliases.form.api_key_desc')}
				</Field.Description>
				<div class="flex items-center gap-1">
					<Input
						id="alias-create-api-key"
						type={showApiKey ? 'text' : 'password'}
						class="font-mono"
						autocomplete="off"
						bind:value={apiKey}
					/>
					<IconButton
						type="button"
						aria-label={showApiKey
							? t('relay.aliases.form.hide_api_key')
							: t('relay.aliases.form.show_api_key')}
						onclick={() => (showApiKey = !showApiKey)}
					>
						<Icon name={showApiKey ? 'eye-off' : 'eye'} size={14} />
					</IconButton>
				</div>
			</Field.Field>
		</FormPanel>
		<!-- 接入参数：模型类型与上下文窗口 -->
		<FormPanel
			id="alias-create-access"
			title={t('relay.common.section_access')}
		>
			<div class="grid gap-2 sm:grid-cols-2">
				<Field.Field class="gap-1">
					<Field.Description
						class="text-xs"
						for="alias-create-model-type"
					>
						{t('relay.aliases.form.model_type_desc')}
					</Field.Description>
					<Select.Root type="single" bind:value={modelType}>
						<Select.Trigger id="alias-create-model-type" class="w-full">
							{modelType}
						</Select.Trigger>
						<Select.Content>
							{#each MODEL_TYPES as type (type)}
								<Select.Item value={type}>{type}</Select.Item>
							{/each}
						</Select.Content>
					</Select.Root>
				</Field.Field>
				<Field.Field class="gap-1">
					<Field.Description
						class="text-xs"
						for="alias-create-context"
					>
						{t('relay.aliases.form.context_window_desc')}
					</Field.Description>
					<Input
						id="alias-create-context"
						type="number"
						min="0"
						step="1"
						bind:value={contextWindow}
					/>
				</Field.Field>
			</div>
		</FormPanel>
		<!-- 接入地址：Base URL -->
		<FormPanel
			id="alias-create-pricing"
			title={t('relay.aliases.form.section_pricing')}
		>
			<Field.Field class="gap-1">
				<Field.Description
					class="text-xs"
					for="alias-create-base-url"
				>
					{t('relay.aliases.form.base_url_desc')}
				</Field.Description>
				<Input
					id="alias-create-base-url"
					bind:value={baseUrl}
					placeholder="https://api.example.com/v1"
				/>
			</Field.Field>
		</FormPanel>
		{#if error}<p class="text-destructive text-xs">{error}</p>{/if}
	</Field.Group>
</FormDialog>
