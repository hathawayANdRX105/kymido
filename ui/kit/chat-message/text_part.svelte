<script lang="ts">
	// 正文片段：Markdown 由 children 注入；流式文本逐字显示，历史消息直接全文。
	import type { Snippet } from 'svelte'
	import Typewriter from './typewriter.svelte'
	import type { ChatFinalPart, ChatTextPart } from './types.js'

	let {
		part,
		streaming,
		resumeFrom = 0,
		onReveal,
		children: render,
	}: {
		part: ChatTextPart | ChatFinalPart
		streaming: boolean
		/** final 之前已经显示过的同 attempt 字符数；打字机从这里继续。 */
		resumeFrom?: number
		onReveal?: (done: boolean) => void
		children?: Snippet<[string]>
	} = $props()

	const isFinal = $derived(part.type === 'final')
</script>

<div class="text-sm leading-7 text-foreground">
	<Typewriter text={part.text} animate={streaming} from={isFinal ? resumeFrom : 0} {onReveal}>
		{#snippet children(shown)}
			{#if render}
				{@render render(shown)}
			{:else}
				<div class="whitespace-pre-wrap [overflow-wrap:anywhere]">{shown}</div>
			{/if}
		{/snippet}
	</Typewriter>
</div>
