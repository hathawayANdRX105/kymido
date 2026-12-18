<script lang="ts">
	// 用户消息：可选中的气泡 + 底部动作托盘；移动端点气泡展开托盘。
	import MessageTray from './message_tray.svelte'
	import { MessageTrayState } from './message_tray_state.svelte.js'
	import type { ChatMessage } from './types.js'

	let { message }: { message: ChatMessage } = $props()
	const tray = new MessageTrayState()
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
	<div
		class="max-w-[86%] min-w-0 cursor-text rounded-2xl rounded-br-md bg-muted px-4 py-2.5 text-sm leading-6 whitespace-pre-wrap text-foreground select-text [overflow-wrap:anywhere]"
	>
		{message.text}
	</div>
	<MessageTray text={message.text} open={tray.open} />
</div>
