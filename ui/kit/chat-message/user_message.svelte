<script lang="ts">
	// 用户消息：可选中的气泡 + 底部动作托盘；移动端点气泡展开托盘。
	// 编辑时气泡原位换成输入框；分支版本翻页在托盘右侧。
	import { t } from '$i18n/index.svelte.js'
	import MessageTray from './message_tray.svelte'
	import { MessageTrayState } from './message_tray_state.svelte.js'
	import type { ChatMessage } from './types.js'

	let {
		message,
		onedit,
		onversion,
	}: {
		message: ChatMessage
		onedit?: (message: ChatMessage, text: string) => void
		onversion?: (message: ChatMessage, direction: 'prev' | 'next') => void
	} = $props()

	const tray = new MessageTrayState()
	let editing = $state(false)
	let draft = $state('')
	let input = $state<HTMLTextAreaElement | null>(null)

	function startEdit(): void {
		draft = message.text
		editing = true
		// 输入框挂载后聚焦并把光标放到末尾。
		queueMicrotask(() => {
			input?.focus()
			input?.setSelectionRange(draft.length, draft.length)
		})
	}

	function cancelEdit(): void {
		editing = false
	}

	function submitEdit(): void {
		const text = draft.trim()
		if (!text) return
		editing = false
		onedit?.(message, text)
	}

	function handleKeydown(event: KeyboardEvent): void {
		// 输入法组合中的回车用于确认候选词，不提交。
		if (event.isComposing) return
		if (event.key === 'Escape') {
			event.preventDefault()
			cancelEdit()
			return
		}
		if (event.key === 'Enter' && !event.shiftKey) {
			event.preventDefault()
			submitEdit()
		}
	}
</script>

<!-- 移动端点面板展开托盘；键盘用户可直接聚焦托盘里的复制按钮。 -->
<!-- svelte-ignore a11y_click_events_have_key_events -->
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div
	class="group flex w-full min-w-0 flex-col items-end gap-1"
	data-chat-role="user"
	data-message-id={message.id}
	onclick={tray.toggle}
>
	{#if editing}
		<div class="flex w-full max-w-[86%] min-w-0 flex-col items-end gap-1.5">
			<textarea
				bind:this={input}
				bind:value={draft}
				rows={Math.min(10, Math.max(2, draft.split('\n').length))}
				class="w-full resize-y rounded-2xl rounded-br-md border border-border bg-background px-4 py-2.5 text-sm leading-6 text-foreground outline-none focus:border-ring"
				onkeydown={handleKeydown}
			></textarea>
			<div class="flex items-center gap-1">
				<button
					type="button"
					class="h-7 rounded-md px-2 text-xs text-muted-foreground hover:text-foreground"
					onclick={cancelEdit}
				>
					{t('common.cancel')}
				</button>
				<button
					type="button"
					class="h-7 rounded-md bg-primary px-2.5 text-xs text-primary-foreground disabled:opacity-50"
					disabled={!draft.trim()}
					onclick={submitEdit}
				>
					{t('kit.chat.composer.send')}
				</button>
			</div>
		</div>
	{:else}
		<div
			class="max-w-[86%] min-w-0 cursor-text rounded-2xl rounded-br-md bg-muted px-4 py-2.5 text-sm leading-6 whitespace-pre-wrap text-foreground select-text [overflow-wrap:anywhere]"
		>
			{message.text}
		</div>
	{/if}
	{#if !editing}
		<MessageTray
			text={message.text}
			open={tray.open}
			onedit={onedit && message.seq != null ? startEdit : undefined}
			version={message.version}
			onversion={onversion ? (direction) => onversion(message, direction) : undefined}
		/>
	{/if}
</div>
