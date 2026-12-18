<script lang="ts">
	// 消息入口：按 ChatMessageKind 分发到对应用户/助手组件。
	import type { Snippet } from 'svelte'
	import AssistantMessage from './assistant_message.svelte'
	import UserMessage from './user_message.svelte'
	import { ChatMessageKind, chatMessageKind, type ChatMessage } from './types.js'

	let {
		message,
		children,
		collapseWork = false,
	}: {
		message: ChatMessage
		children?: Snippet<[string]>
		/** 回合结束时用户不在看会话：强制折叠工作过程。 */
		collapseWork?: boolean
	} = $props()

	const kind = $derived(chatMessageKind(message.role))
</script>

{#if kind === ChatMessageKind.User}
	<UserMessage {message} />
{:else}
	<AssistantMessage {message} {children} {collapseWork} />
{/if}
