<script module lang="ts">
	import ExMarkdown from 'svelte-exmarkdown'
	import { gfmPlugin } from 'svelte-exmarkdown/gfm'
	import rehypeSanitize from 'rehype-sanitize'

	// 模型输出是不可信内容：保留 Markdown 语义，但过滤原始 HTML 和危险 URL。
	const plugins = [gfmPlugin(), { rehypePlugin: rehypeSanitize }]
</script>

<script lang="ts">
	import type { SvelteHTMLElements } from 'svelte/elements'
	import MarkdownBlock from './markdown_block.svelte'

	let { source }: { source: string } = $props()
</script>

<!-- 代码块与表格统一包进折叠容器：短内容不出现按钮，长内容限高并可展开。 -->
{#snippet pre(props: SvelteHTMLElements['pre'])}
	<MarkdownBlock kind="code">{@render props.children?.()}</MarkdownBlock>
{/snippet}
{#snippet table(props: SvelteHTMLElements['table'])}
	<MarkdownBlock kind="table">{@render props.children?.()}</MarkdownBlock>
{/snippet}

<div class="markdown">
	<ExMarkdown md={source} {plugins} {pre} {table} />
</div>

<style>
	.markdown {
		min-width: 0;
		max-width: 100%;
		color: var(--foreground);
		font-size: 0.9375rem;
		line-height: 1.75;
		overflow-wrap: anywhere;
		user-select: text;
	}
	.markdown :global(:where(p, ul, ol, blockquote, pre, table, hr)) {
		margin-block: 1em;
	}
	.markdown :global(> :first-child) {
		margin-top: 0;
	}
	.markdown :global(> :last-child) {
		margin-bottom: 0;
	}
	.markdown :global(:where(h1, h2, h3, h4, h5, h6)) {
		margin-block: 1.3em 0.5em;
		font-weight: 600;
		line-height: 1.4;
		color: var(--text-title);
	}
	.markdown :global(h1) {
		font-size: 1.5em;
	}
	.markdown :global(h2) {
		font-size: 1.3em;
	}
	.markdown :global(h3) {
		font-size: 1.125em;
	}
	.markdown :global(ul) {
		list-style-type: disc;
		padding-left: 1.5em;
	}
	.markdown :global(ol) {
		list-style-type: decimal;
		padding-left: 1.5em;
	}
	.markdown :global(li > :where(ul, ol, p)) {
		margin-block: 0.35em;
	}
	.markdown :global(.contains-task-list) {
		list-style-type: none;
	}
	.markdown :global(input[type='checkbox']) {
		margin-right: 0.5em;
	}
	.markdown :global(blockquote) {
		border-left: 3px solid var(--border);
		padding-left: 1em;
		color: var(--muted-foreground);
	}
	.markdown :global(a) {
		color: var(--accent-text);
		text-decoration: underline;
		text-underline-offset: 0.2em;
	}
	.markdown :global(a:hover) {
		color: var(--foreground);
	}
	.markdown :global(a:focus-visible) {
		outline: 2px solid var(--ring);
		outline-offset: 3px;
		border-radius: var(--radius-md);
	}
	.markdown :global(code) {
		border-radius: var(--radius-md);
		background: var(--muted);
		padding: 0.15em 0.35em;
		font-family: var(--ui-font-mono);
		font-size: 0.85em;
	}
	/* 折叠面板：头部行（格式 + 复制）、底部分段滚动的主体与底部展开条。 */
	.markdown :global(.markdown-block) {
		position: relative;
		margin-block: 1em;
		overflow: hidden;
		border: 1px solid var(--border);
		border-radius: var(--radius);
		background: var(--card);
	}
	.markdown :global(.markdown-block-head) {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 0.5em;
		padding: 0.2em 0.6em;
		border-bottom: 1px solid var(--border);
		font-size: 0.75rem;
		line-height: 1.7;
	}
	.markdown :global(.markdown-block-title) {
		display: inline-flex;
		align-items: center;
		gap: 0.25em;
		min-width: 0;
		overflow: hidden;
		color: var(--muted-foreground);
		font-family: var(--ui-font-mono);
		font-size: inherit;
		cursor: pointer;
	}
	.markdown :global(.markdown-block-label) {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.markdown :global(.markdown-block-title:not(:disabled):hover) {
		color: var(--foreground);
	}
	.markdown :global(.markdown-block-title:disabled) {
		cursor: default;
	}
	.markdown :global(.markdown-block-copy) {
		flex-shrink: 0;
		color: var(--muted-foreground);
		font-size: inherit;
		cursor: pointer;
	}
	.markdown :global(.markdown-block-copy) {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		flex-shrink: 0;
		min-width: 1.5rem;
		min-height: 1.5rem;
		color: var(--muted-foreground);
		cursor: pointer;
	}
	.markdown :global(.markdown-block-copy:hover) {
		color: var(--foreground);
	}
	/* 底部展开条：折叠时是透明→底色的渐变罩，展开后只剩居中的图标。 */
	.markdown :global(.markdown-block-more) {
		position: absolute;
		inset-inline: 0;
		bottom: 0;
		display: flex;
		align-items: center;
		justify-content: center;
		width: 100%;
		height: 3rem;
		background: linear-gradient(to top, var(--card) 25%, transparent);
		color: var(--muted-foreground);
		cursor: pointer;
	}
	.markdown :global(.markdown-block.is-expanded .markdown-block-more) {
		position: static;
		height: auto;
		padding-block: 0.25rem;
		background: none;
	}
	.markdown :global(.markdown-block-more:hover) {
		color: var(--foreground);
	}
	.markdown :global(.markdown-block pre),
	.markdown :global(.markdown-block .markdown-table) {
		margin-block: 0;
	}
	.markdown :global(pre) {
		max-width: 100%;
		/* 折叠时不滚动；展开后只允许横向滚动，纵向交给页面。 */
		overflow: hidden;
		border: 1px solid var(--border);
		border-radius: var(--radius);
		background: var(--card);
		padding: 1em;
		white-space: pre;
		overflow-wrap: normal;
		scrollbar-width: thin;
		scrollbar-color: color-mix(in oklch, var(--foreground) 18%, transparent) transparent;
	}
	.markdown :global(.markdown-block.is-expanded pre),
	.markdown :global(.markdown-block.is-expanded .markdown-table) {
		overflow-x: auto;
		overflow-y: hidden;
	}
	.markdown :global(.markdown-block pre) {
		border: 0;
		border-radius: 0;
	}
	.markdown :global(pre code) {
		background: none;
		padding: 0;
		font-size: 0.85em;
	}
	.markdown :global(table) {
		max-width: 100%;
		border-collapse: collapse;
		font-size: 0.9em;
	}
	.markdown :global(.markdown-table) {
		max-width: 100%;
		overflow: hidden;
		scrollbar-width: thin;
		scrollbar-color: color-mix(in oklch, var(--foreground) 18%, transparent) transparent;
	}
	.markdown :global(thead th) {
		position: sticky;
		/* 上移 1px 盖住表头与面板头之间的缝隙。 */
		top: -1px;
		z-index: 1;
		/* collapse 模式下 sticky 单元格的边框不跟随，用内阴影画底线。 */
		border-top: 0;
		box-shadow: inset 0 -1px 0 var(--border);
	}
	.markdown :global(:where(th, td)) {
		border: 1px solid var(--border);
		padding: 0.5em 0.8em;
		text-align: start;
		overflow-wrap: normal;
	}
	.markdown :global(:where(th, td)[align='left']) {
		text-align: left;
	}
	.markdown :global(:where(th, td)[align='center']) {
		text-align: center;
	}
	.markdown :global(:where(th, td)[align='right']) {
		text-align: right;
	}
	.markdown :global(th) {
		background: var(--muted);
		font-weight: 600;
	}
	.markdown :global(img) {
		max-width: 100%;
		height: auto;
	}
	.markdown :global(hr) {
		border-top: 1px solid var(--border);
	}
	/* 手机宽度：收紧内边距，表格按列均分宽度并换行，不再单行横向拉长。 */
	@media (max-width: 639px) {
		.markdown :global(pre) {
			padding: 0.75em;
		}
		.markdown :global(.markdown-block table) {
			width: 100%;
			table-layout: fixed;
		}		.markdown :global(:where(th, td)) {
			padding: 0.35em 0.55em;
			overflow-wrap: anywhere;
		}
	}
</style>
