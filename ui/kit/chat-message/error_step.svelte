<script lang="ts">
	// 错误面板：一行 "error • 摘要"，点击展开完整错误文本。
	// 只展示 turn 的失败原因（ChatMessage.error），不是消息片段，不会回传给模型。
	import * as Collapsible from '$kit/collapsible/index.js'

	let { error }: { error: string } = $props()

	let open = $state(false)

	/** 把旧文案的 "Failed: " / "error • " 前缀去掉，统一由面板展示为 "error • 详情"。 */
	function normalizeError(text: string): string {
		const trimmed = text.trim()
		if (trimmed === 'Failed') return ''
		return trimmed.replace(/^Failed:\s*/, '').replace(/^error\s*•\s*/, '').trim()
	}

	const detail = $derived(normalizeError(error))
	const headline = $derived(detail.split('\n', 1)[0] ?? detail)
</script>

<div class="w-full min-w-0 text-sm" data-chat-error>
	<Collapsible.Root bind:open class="max-w-full">
		<Collapsible.Trigger
			class="flex h-4 w-full max-w-full min-w-0 cursor-pointer items-center text-left"
			aria-label="error"
		>
			<span class="min-w-0 flex-1 truncate text-xs leading-none text-muted-foreground" title={detail}>
				<span class="font-medium text-destructive">error</span>{#if headline}{' • '}{headline}{/if}
			</span>
		</Collapsible.Trigger>
		<Collapsible.Content forceMount class="max-w-full min-w-0 overflow-hidden">
			{#if open}
				<pre
					class="error-detail mt-1.5 max-h-56 w-full overflow-auto rounded-md bg-muted/60 px-2.5 py-2 font-mono text-xs leading-5 whitespace-pre-wrap text-destructive [overflow-wrap:anywhere]">{detail}</pre>
			{/if}
		</Collapsible.Content>
	</Collapsible.Root>
</div>

<style>
	/* 错误详情滚动条：更小、更透明，悬停时略深。 */
	.error-detail {
		scrollbar-width: thin;
		scrollbar-color: color-mix(in oklch, var(--foreground) 12%, transparent) transparent;
	}
	.error-detail::-webkit-scrollbar {
		width: 3px;
		height: 3px;
	}
	.error-detail::-webkit-scrollbar-track {
		background: transparent;
	}
	.error-detail::-webkit-scrollbar-thumb {
		border-radius: 9999px;
		background-color: color-mix(in oklch, var(--foreground) 12%, transparent);
	}
	.error-detail::-webkit-scrollbar-thumb:hover {
		background-color: color-mix(in oklch, var(--foreground) 28%, transparent);
	}
</style>
