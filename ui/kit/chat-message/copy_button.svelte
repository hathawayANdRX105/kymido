<script lang="ts">
	// 消息复制按钮：复制成功后短暂显示对勾。显隐由外层托盘控制。
	import { onDestroy } from 'svelte'
	import { Icon } from '$ui/icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { t } from '$i18n/index.svelte.js'

	let { text, class: className }: { text: string; class?: string } = $props()

	let copied = $state(false)
	let resetCopied: (() => void) | undefined

	onDestroy(() => resetCopied?.())

	async function copy(): Promise<void> {
		if (!text) return
		await navigator.clipboard.writeText(text)
		copied = true
		resetCopied?.()
		const handle = setTimeout(() => (copied = false), 1600)
		resetCopied = () => clearTimeout(handle)
	}
</script>

<IconButton
	size="sm"
	onclick={copy}
	aria-label={copied ? t('kit.chat.copied') : t('kit.chat.copy')}
	title={copied ? t('kit.chat.copied') : t('kit.chat.copy')}
	class={className}
>
	<Icon name={copied ? 'check' : 'copy'} size={13} />
</IconButton>
