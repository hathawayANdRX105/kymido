<script lang="ts">
	// 渠道连接字段：粘贴解析、Base URL 与密钥。
	// 只负责输入与解析，不负责提交；调用方绑定 baseUrl / keys（换行分隔的密钥串）。
	// 密钥按按钮（chip）展示：每条一个复制按钮与删除按钮，不再用多行文本框，
	// 复制与删除都是单击一次；新密钥从底部输入框回车或点「添加」进入列表。
	import { Button } from '$kit/button/index.js'
	import { CopyButton } from '$kit/action-icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { Description as FieldDescription, Field } from '$kit/field/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { Input } from '$kit/input/index.js'
	import { Textarea } from '$kit/textarea/index.js'
	import { parseUpstreamText, type ParsedUpstream } from '$helper/upstream_paste_parse.js'
	import { addKeyValue, maskKey, removeKeyValue, splitKeys } from '$helper/key_list.js'
	import { t } from '$i18n/index.svelte.js'
	import type { Snippet } from 'svelte'

	let {
		baseUrl = $bindable(''),
		keys = $bindable(''),
		editing = false,
		onparsed,
		onurlchange,
		onkeyschange,
		details,
	}: {
		baseUrl?: string
		keys?: string
		/** 是否处于编辑模式（影响密钥区描述文案）。 */
		editing?: boolean
		/** 解析出 URL/密钥后的回调（名称推导等由调用方处理）。 */
		onparsed?: (parsed: ParsedUpstream) => void
		/** 用户手改 Base URL 时回调（同样用于名称推导）。 */
		onurlchange?: (url: string) => void
		/** 密钥列表变化时回调（chip 增删/解析合并，换行分隔）。 */
		onkeyschange?: (keys: string) => void
		/** 解析面板之后、URL 之前的字段（渠道名称、协议）。 */
		details?: Snippet
	} = $props()

	// 粘贴解析区原文；按钮与输入都会触发解析回填。
	let rawPaste = $state('')
	// 待添加的新密钥：回车或按钮把它并入 keys。
	let newKey = $state('')

	const keyList = $derived(splitKeys(keys))

	// 密钥集变更的唯一出口：本地回写（bindable）+ 显式回调（跨层可靠）。
	function setKeys(next: string[]): void {
		keys = next.join('\n')
		onkeyschange?.(keys)
	}

	// URL（解析到新 URL 时总是覆盖 —— 与密钥一样「最新解析结果即真相」；
	// 密钥按行合并去重。applyUrl=false 的场景也回写 URL：连续粘贴多条配置时
	// 接入地址始终跟随最后一次解析出的 URL。
	function applyParsedUpstream(applyUrl: boolean): void {
		const parsed = parseUpstreamText(rawPaste)
		if (parsed.url) baseUrl = parsed.url
		if (parsed.keys.length > 0) {
			let merged = splitKeys(keys)
			for (const key of parsed.keys) merged = addKeyValue(merged, key)
			setKeys(merged)
		}
		if (parsed.url) {
			onurlchange?.(parsed.url)
			if (applyUrl) onparsed?.(parsed)
		}
	}

	// 连续粘贴：每次 onpaste 追加到已有内容后面（各占一行），不清空上一条；
	// 手动输入/编辑仍走 oninput 常规覆盖。
	function onPasteText(event: ClipboardEvent): void {
		const pasted = event.clipboardData?.getData('text') ?? ''
		if (!pasted.trim() || !rawPaste.trim()) return
		event.preventDefault()
		rawPaste = `${rawPaste.replace(/\n+$/, '')}\n${pasted.replace(/\n+$/, '')}`
		applyParsedUpstream(false)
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

	function addKey(): void {
		if (!newKey.trim()) return
		setKeys(addKeyValue(keyList, newKey))
		newKey = ''
	}

	function removeKey(key: string): void {
		setKeys(removeKeyValue(splitKeys(keys), key))
	}
</script>

<div class="flex flex-col gap-2">
	<Field>
		<FieldDescription>{t('relay.channels.form.paste_desc')}</FieldDescription>
		<div class="flex flex-col gap-2">
			<Textarea
				id="channel-paste"
				bind:value={rawPaste}
				rows={2}
				class="break-all whitespace-pre-wrap"
				placeholder={t('relay.channels.form.paste_placeholder')}
				oninput={() => applyParsedUpstream(false)}
				onpaste={onPasteText}
			/>
			<div class="flex flex-nowrap items-center justify-end gap-2" role="group" aria-label={t('relay.channels.form.paste_actions')}>
				<Button type="button" variant="outline" size="sm" disabled={!rawPaste} onclick={() => (rawPaste = '')}>
					<Icon name="x" size={14} />
					{t('relay.channels.form.paste_clear')}
				</Button>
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
	<Field>
		<FieldDescription>{t('relay.channels.form.base_url_desc')}</FieldDescription>
		<Input
			id="channel-base-url"
			bind:value={baseUrl}
			placeholder="https://api.openai.com/v1"
			oninput={() => onurlchange?.(baseUrl)}
		/>
	</Field>
	<Field>
		<FieldDescription>
			{editing ? t('relay.channels.form.keys_edit_hint') : t('relay.channels.form.keys_hint')}
		</FieldDescription>
		<div class="flex flex-col gap-2">
			{#if keyList.length > 0}
				<ul class="flex flex-wrap gap-1.5" aria-label={t('relay.channels.form.keys_label')}>
					{#each keyList as key (key)}
						<li
							class="inline-flex min-w-0 max-w-full items-center rounded-lg border border-border/70 bg-background/40 pl-1 pr-0.5"
						>
							<CopyButton
								oncopy={() => navigator.clipboard.writeText(key)}
								text={maskKey(key)}
								size="sm"
								iconSize={13}
								class="h-7 gap-1 px-1.5 text-xs font-mono"
								label={t('relay.channels.form.key_copy_hint')}
								copiedLabel={t('relay.channels.form.key_copied')}
							/>
							<IconButton
								type="button"
								size="sm"
								class="size-6 text-muted-foreground hover:text-destructive"
								aria-label={t('relay.channels.form.key_remove')}
								onclick={() => removeKey(key)}
							>
								<Icon name="x" size={12} />
							</IconButton>
						</li>
					{/each}
				</ul>
			{/if}
			<div class="flex items-center gap-2">
				<Input
					id="channel-keys"
					bind:value={newKey}
					placeholder={t('relay.channels.form.keys_add_placeholder')}
					wrapperClass="min-w-0 flex-1"
					onkeydown={(event: KeyboardEvent) => {
						if (event.key !== 'Enter') return
						event.preventDefault()
						addKey()
					}}
				/>
				<Button
					type="button"
					variant="outline"
					size="sm"
					disabled={!newKey.trim()}
					onclick={addKey}
				>
					<Icon name="plus" size={13} />
					{t('relay.channels.form.keys_add')}
				</Button>
			</div>
		</div>
	</Field>
	{#if details}{@render details()}{/if}
</div>
