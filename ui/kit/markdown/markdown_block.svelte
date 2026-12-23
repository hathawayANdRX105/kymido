<script lang="ts">
	// 长代码块与宽表格的折叠容器：默认限高，内容溢出时提供展开/收起。
	// 由 markdown.svelte 作为 pre / table 的渲染片段使用，children 是原始内容。
	import type { Snippet } from 'svelte'
	import { t } from '$i18n/index.svelte.js'

	let { kind = 'code', children }: { kind?: 'code' | 'table'; children?: Snippet } = $props()

	let expanded = $state(false)
	let overflowing = $state(false)
	let target = $state<HTMLElement | null>(null)
	let measured = false

	// 只在挂载后量一次：限高状态下内容超出可视区（纵向或横向）才显示切换按钮。
	$effect(() => {
		const element = target
		if (!element || measured) return
		measured = true
		overflowing =
			element.scrollHeight > element.clientHeight + 1 ||
			element.scrollWidth > element.clientWidth + 1
	})
</script>

<div class="markdown-block" class:is-expanded={expanded}>
	{#if kind === 'table'}
		<table bind:this={target}>{@render children?.()}</table>
	{:else}
		<pre bind:this={target}>{@render children?.()}</pre>
	{/if}
	{#if overflowing}
		<button type="button" class="markdown-block-toggle" onclick={() => (expanded = !expanded)}>
			{expanded ? t('common.collapse') : t('common.expand')}
		</button>
	{/if}
</div>
