<script lang="ts">
	// 渠道弹窗「基本信息」分区：粘贴解析/URL/密钥排在最前，名称与协议随后。
	// 名称与 URL 都是自动推导：粘贴解析出 URL 时同步推导名称；用户手动改过后
	// 再解析不会覆盖（touched 标记）。具体交互在 $kit 的共享组件里，
	// 渠道页与 Harness 配置面板共用同一实现。
	import { FormPanel } from '$kit/form-panel/index.js'
	import { Input } from '$kit/input/index.js'
	import * as Field from '$kit/field/index.js'
	import { ProtocolSelect } from '$kit/protocol-select/index.js'
	import { ConnectionFields } from '$kit/connection-fields/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { deriveChannelName, uniqueChannelName } from './derive.js'

	let {
		name = $bindable(''),
		channelType = $bindable('openai'),
		baseUrl = $bindable(''),
		keys = $bindable(''),
		editing = false,
		existingNames = [],
		onkeyschange,
	}: {
		name?: string
		channelType?: string
		baseUrl?: string
		keys?: string
		/** 是否处于编辑模式（影响密钥区描述文案）。 */
		editing?: boolean
		/** 已有渠道名：推导出的名字与之冲突时自增编号。 */
		existingNames?: string[]
		/** 密钥列表变化时透传给上层（跨层回写）。 */
		onkeyschange?: (keys: string) => void
	} = $props()

	// 名称是否被用户手动改过：改过之后自动推导不再覆盖。
	// 编辑态（已有渠道）名称视为既定，URL 变化也不覆盖；新建态才能自动推导。
	let nameEdited = $state(false)
	const nameLocked = $derived(nameEdited || editing)

	function onNameInput(): void {
		nameEdited = true
	}

	// 拿到一个 URL（粘贴解析或手改 URL）：名称未锁定时自动推导名称。
	// 推导结果与已有渠道重名时自增编号（upstream-1.example → upstream-1.example 2）。
	function fillDerivedName(url: string): void {
		if (nameLocked || !url) return
		const derived = deriveChannelName(url)
		if (derived) name = uniqueChannelName(derived, existingNames)
	}

	// 解析出 URL 后：名称未手改时用新 URL 推导名称（自动填充渠道名）。
	function onParsed(parsed: { url: string; keys: string[] }): void {
		fillDerivedName(parsed.url)
	}
</script>

<FormPanel id="channel-basic" title={t('relay.common.section_details')}>
	<ConnectionFields bind:baseUrl bind:keys {editing} onparsed={onParsed} onurlchange={fillDerivedName} {onkeyschange}>
		{#snippet details()}
			<Field.Field class="gap-1">
				<Field.Description class="text-xs" for="channel-name">{t('relay.channels.form.name_desc')}</Field.Description>
				<Input id="channel-name" bind:value={name} placeholder={deriveChannelName(baseUrl) ?? 'openai-main'} oninput={onNameInput} />
			</Field.Field>
			<Field.Field class="gap-1">
				<Field.Description class="text-xs">{t('relay.channels.form.type_desc')}</Field.Description>
				<ProtocolSelect bind:value={channelType} />
			</Field.Field>
		{/snippet}
	</ConnectionFields>
</FormPanel>
