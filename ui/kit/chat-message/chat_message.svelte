<script lang="ts">
	// 消息入口：按 ChatMessageKind 分发到对应用户/助手组件。
	import type { Snippet } from 'svelte'
	import AssistantMessage from './assistant_message.svelte'
	import UserMessage from './user_message.svelte'
	import { ChatMessageKind, chatMessageKind, type ChatMessage, type ChatToolDetailLoader } from './types.js'

	let {
		message,
		children,
		collapseWork = false,
		onedit,
		onversion,
		onloaddetail,
	}: {
		message: ChatMessage
		children?: Snippet<[string]>
		/** 回合结束时用户不在看会话：强制折叠工作过程。 */
		collapseWork?: boolean
		/** 用户消息的编辑入口；不传则不显示编辑动作。 */
		onedit?: (message: ChatMessage, text: string) => void
		/** 分支版本切换；不传则不显示翻页。 */
		onversion?: (message: ChatMessage, direction: 'prev' | 'next') => void
		/** 展开被截断的工具内容时取全文的入口。 */
		onloaddetail?: ChatToolDetailLoader
	} = $props()

	const kind = $derived(chatMessageKind(message.role))
</script>

{#if kind === ChatMessageKind.User}
	<UserMessage {message} {onedit} {onversion} />
{:else}
	<AssistantMessage {message} {children} {collapseWork} {onloaddetail} />
{/if}
