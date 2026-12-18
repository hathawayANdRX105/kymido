<script lang="ts">
	// 渠道弹窗「基本信息」分区：名称、协议按钮组、连接字段（粘贴解析/URL/密钥）。
	// 具体交互在 $kit 的共享组件里，渠道页与 Harness 配置面板共用同一实现。
	import { FormPanel } from '$kit/form-panel/index.js'
	import { Input } from '$kit/input/index.js'
	import * as Field from '$kit/field/index.js'
	import { ProtocolSelect } from '$kit/protocol-select/index.js'
	import { ConnectionFields } from '$kit/connection-fields/index.js'
	import { t } from '$i18n/index.svelte.js'

	let {
		name = $bindable(''),
		channelType = $bindable('openai'),
		baseUrl = $bindable(''),
		keys = $bindable(''),
		editing = false,
	}: {
		name?: string
		channelType?: string
		baseUrl?: string
		keys?: string
		/** 是否处于编辑模式（影响密钥区描述文案）。 */
		editing?: boolean
	} = $props()
</script>

<FormPanel id="channel-basic" title={t('relay.common.section_details')}>
	<Field.Field>
		<Field.Description class="text-xs" for="channel-name">{t('relay.channels.form.name_desc')}</Field.Description>
		<Input id="channel-name" bind:value={name} placeholder="openai-main" />
	</Field.Field>
	<Field.Field>
		<Field.Description class="text-xs">{t('relay.channels.form.type_desc')}</Field.Description>
		<ProtocolSelect bind:value={channelType} />
	</Field.Field>
	<ConnectionFields bind:baseUrl bind:keys {editing} />
</FormPanel>
