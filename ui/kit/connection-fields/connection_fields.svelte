<script lang="ts">
	// 渠道连接字段：粘贴解析、Base URL 与密钥。
	// 只负责输入与解析，不负责提交；调用方绑定 baseUrl / keys。
	import { Button } from '$kit/button/index.js'
	import { Description as FieldDescription, Field } from '$kit/field/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { Input } from '$kit/input/index.js'
	import { Textarea } from '$kit/textarea/index.js'
	import { parseUpstreamText } from '$helper/upstream_paste_parse.js'
	import { t } from '$i18n/index.svelte.js'

	let {
		baseUrl = $bindable(''),
		keys = $bindable(''),
		editing = false,
	}: {
		baseUrl?: string
		keys?: string
		/** 是否处于编辑模式（影响密钥区描述文案）。 */
		editing?: boolean
	} = $props()

	// 粘贴解析区原文；按钮与输入都会触发解析回填。
	let rawPaste = $state('')

	// 密钥按行解析：每行一个完整密钥（行内逗号/空格不再是分隔符）。
	function splitKeys(value: string): string[] {
		return [...new Set(value.split('\n').map((entry) => entry.trim()).filter(Boolean))]
	}

	// URL（取最后一个）仅在显式动作时覆盖；密钥按行合并去重。
	function applyParsedUpstream(applyUrl: boolean): void {
		const parsed = parseUpstreamText(rawPaste)
		if (applyUrl && parsed.url) baseUrl = parsed.url
		if (parsed.keys.length === 0) return
		const merged = splitKeys(keys)
		for (const key of parsed.keys) {
			if (!merged.includes(key)) merged.push(key)
		}
		keys = merged.join('\n')
	}

	// 粘贴：读取剪贴板回填原文并解析；读不到时保留现有内容，不先清空。
	async function pasteUpstreamText(): Promise<void> {
		let pasted = ''
		try {
			pasted = await navigator.clipboard.readText()
		} catch {
			// 剪贴板不可用时聚焦输入框，用户可直接手动粘贴。
			document.getElementById('channel-paste')?.focus()
			return
		}
		if (!pasted.trim()) return
		rawPaste = pasted
		applyParsedUpstream(true)
	}
</script>

<div class="flex flex-col gap-4">
	<Field class="gap-1">
		<FieldDescription class="!mt-0">{t('relay.channels.form.paste_desc')}</FieldDescription>
		<div class="flex flex-col gap-2">
			<Textarea
				id="channel-paste"
				bind:value={rawPaste}
				rows={2}
				placeholder={t('relay.channels.form.paste_placeholder')}
				oninput={() => applyParsedUpstream(false)}
			/>
			<div class="flex flex-nowrap items-center justify-end gap-2" role="group" aria-label={t('relay.channels.form.paste_actions')}>
				<Button type="button" variant="outline" size="sm" onclick={pasteUpstreamText}>
					<Icon name="copy" size={14} />
					{t('relay.channels.form.paste_import')}
				</Button>
				<Button type="button" variant="outline" size="sm" onclick={() => applyParsedUpstream(true)}>
					<Icon name="eraser" size={14} />
					{t('relay.channels.form.parse_action')}
				</Button>
			</div>
		</div>
	</Field>
	<Field class="gap-1">
		<FieldDescription class="!mt-0">{t('relay.channels.form.base_url_desc')}</FieldDescription>
		<Input id="channel-base-url" bind:value={baseUrl} placeholder="https://api.openai.com/v1" />
	</Field>
	<Field class="gap-1">
		<FieldDescription class="!mt-0">
			{editing ? t('relay.channels.form.keys_edit_hint') : t('relay.channels.form.keys_hint')}
		</FieldDescription>
		<Textarea id="channel-keys" bind:value={keys} rows={3} placeholder="sk-...&#10;sk-..." />
	</Field>
</div>
