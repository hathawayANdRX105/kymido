<script module lang="ts">
	import ExMarkdown from 'svelte-exmarkdown'
	import { gfmPlugin } from 'svelte-exmarkdown/gfm'
	import rehypeSanitize from 'rehype-sanitize'

	// 模型输出是不可信内容：保留 Markdown 语义，但过滤原始 HTML 和危险 URL。
	const plugins = [gfmPlugin(), { rehypePlugin: rehypeSanitize }]
</script>

<script lang="ts">
	let { source }: { source: string } = $props()
</script>

<div class="markdown">
	<ExMarkdown md={source} {plugins} />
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
	.markdown :global(pre) {
		max-width: 100%;
		/* 长代码块（目录树等）在面板内双向滚动，不把整页擑长。 */
		max-height: 22rem;
		overflow: auto;
		border: 1px solid var(--border);
		border-radius: var(--radius);
		background: var(--card);
		padding: 1em;
		white-space: pre;
		overflow-wrap: normal;
		scrollbar-width: thin;
		scrollbar-color: color-mix(in oklch, var(--foreground) 18%, transparent) transparent;
	}
	.markdown :global(pre code) {
		background: none;
		padding: 0;
		font-size: 0.85em;
	}
	.markdown :global(table) {
		display: block;
		max-width: 100%;
		/* 宽表格同 pre：内部双向滚动，表头在纵向滚动时保持可见。 */
		max-height: 22rem;
		overflow: auto;
		border-collapse: collapse;
		font-size: 0.9em;
		scrollbar-width: thin;
		scrollbar-color: color-mix(in oklch, var(--foreground) 18%, transparent) transparent;
	}
	.markdown :global(thead th) {
		position: sticky;
		top: 0;
		z-index: 1;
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
	/* 手机宽度：收紧内边距，让长内容更早换行（字号保持可读）。 */
	@media (max-width: 639px) {
		.markdown :global(pre) {
			max-height: 18rem;
			padding: 0.75em;
		}
		.markdown :global(table) {
			max-height: 18rem;
		}
		.markdown :global(:where(th, td)) {
			padding: 0.35em 0.55em;
		}
	}
</style>
