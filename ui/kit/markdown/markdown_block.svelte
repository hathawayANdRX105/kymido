<script lang="ts">
	// 代码块 / 表格面板：顶部行（格式标签 + 复制）、可折叠主体与底部渐变展开条。
	// 由 markdown.svelte 作为 pre / table 的渲染片段使用，children 是原始内容。
	// 折叠高度用 svelte/motion 的补间动画，点击标题行或底部条都能切换。
	import { tweened } from 'svelte/motion'
	import { cubicOut } from 'svelte/easing'
	import type { Snippet } from 'svelte'
	import { t } from '$i18n/index.svelte.js'

	let { kind = 'code', children }: { kind?: 'code' | 'table'; children?: Snippet } = $props()

	// 折叠后的可视高度（px），与 markdown.svelte 的限高一致。
	const COLLAPSED = 18 * 16

	let target = $state<HTMLElement | null>(null)
	let fullHeight = $state(COLLAPSED)
	let overflowing = $state(false)
	let expanded = $state(false)
	let language = $state('')
	let copied = $state(false)
	let measured = false
	const height = tweened(COLLAPSED, { duration: 220, easing: cubicOut })

	// 只在挂载后量一次：内容在折叠高度下溢出（纵向或横向）才允许展开。
	$effect(() => {
		const element = target
		if (!element || measured) return
		measured = true
		fullHeight = element.scrollHeight
		overflowing = fullHeight > COLLAPSED + 1 || element.scrollWidth > element.clientWidth + 1
		const code = element.querySelector('code')
		const match = code?.className.match(/language-([\w+-]+)/)
		if (match) language = match[1]
	})

	function toggle(): void {
		if (!overflowing) return
		expanded = !expanded
		void height.set(expanded ? fullHeight : COLLAPSED)
	}

	async function copy(): Promise<void> {
		const text = target?.innerText ?? ''
		try {
			await navigator.clipboard.writeText(text)
			copied = true
			setTimeout(() => (copied = false), 1200)
		} catch {
			// 剪贴板不可用时保持原样，不打断阅读。
		}
	}

	const label = $derived(kind === 'table' ? t('kit.markdown.table') : language || t('kit.markdown.code'))
</script>

<div class="markdown-block" class:is-expanded={expanded}>
	<div class="markdown-block-head">
		<button
			type="button"
			class="markdown-block-title"
			aria-expanded={expanded}
			aria-label={overflowing ? t('kit.markdown.toggle') : label}
			disabled={!overflowing}
			onclick={toggle}
		>
			{label}
		</button>
		<button type="button" class="markdown-block-copy" onclick={copy}>
			{copied ? t('kit.markdown.copied') : t('kit.markdown.copy')}
		</button>
	</div>
	{#if kind === 'table'}
		<div class="markdown-table" bind:this={target} style:max-height={`${$height}px`}>
			<table>{@render children?.()}</table>
		</div>
	{:else}
		<pre bind:this={target} style:max-height={`${$height}px`}>{@render children?.()}</pre>
	{/if}
	{#if overflowing}
		<button
			type="button"
			class="markdown-block-more"
			aria-label={expanded ? t('common.collapse') : t('common.expand')}
			onclick={toggle}
		>
			<span>{expanded ? t('common.collapse') : t('common.expand')}</span>
		</button>
	{/if}
</div>
