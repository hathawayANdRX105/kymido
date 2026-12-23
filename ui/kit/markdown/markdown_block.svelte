<script lang="ts">
	// 代码块 / 表格面板：顶部行（格式标签 + 折叠图标 + 复制）、可折叠主体与底部渐变展开条。
	// 由 markdown.svelte 作为 pre / table 的渲染片段使用，children 是原始内容。
	// 折叠高度用 svelte/motion 的补间动画，点击标题行或底部条都能切换。
	import { tweened } from 'svelte/motion'
	import { cubicOut } from 'svelte/easing'
	import type { Snippet } from 'svelte'
	import { Icon } from '$ui/icon/index.js'
	import { t } from '$i18n/index.svelte.js'

	let { kind = 'code', children }: { kind?: 'code' | 'table'; children?: Snippet } = $props()

	// 折叠后的可视高度（px）。
	const COLLAPSED = 18 * 16

	// 代码块语言 → header 的英文格式名；未列出的语言原样大写显示。
	const LANGUAGE_NAMES: Record<string, string> = {
		bash: 'Bash',
		sh: 'Shell',
		shell: 'Shell',
		zsh: 'Zsh',
		python: 'Python',
		py: 'Python',
		ts: 'TypeScript',
		typescript: 'TypeScript',
		js: 'JavaScript',
		javascript: 'JavaScript',
		json: 'JSON',
		jsonc: 'JSON',
		sql: 'SQL',
		yaml: 'YAML',
		yml: 'YAML',
		md: 'Markdown',
		markdown: 'Markdown',
		svelte: 'Svelte',
		css: 'CSS',
		html: 'HTML',
		xml: 'XML',
		diff: 'Diff',
		toml: 'TOML',
		ini: 'INI',
		go: 'Go',
		rust: 'Rust',
		zig: 'Zig',
		java: 'Java',
		kotlin: 'Kotlin',
		c: 'C',
		cpp: 'C++',
		csharp: 'C#',
		ruby: 'Ruby',
		php: 'PHP',
		text: 'Plain Text',
		txt: 'Plain Text',
		plaintext: 'Plain Text',
	}

	let target = $state<HTMLElement | null>(null)
	let fullHeight = $state(COLLAPSED)
	let overflowing = $state(false)
	let expanded = $state(false)
	let language = $state('')
	let copied = $state(false)
	const height = tweened(COLLAPSED, { duration: 220, easing: cubicOut })

	// 内容尺寸变化时（流式输出、字体加载）重新判断是否溢出；展开期间不测量，避免与补间互相触发。
	$effect(() => {
		const element = target
		if (!element) return
		const measure = () => {
			if (expanded) return
			fullHeight = element.scrollHeight
			overflowing = fullHeight > COLLAPSED + 1 || element.scrollWidth > element.clientWidth + 1
		}
		measure()
		const code = element.querySelector('code')
		const match = code?.className.match(/language-([\w+-]+)/)
		if (match) language = match[1]
		const observer = new ResizeObserver(measure)
		observer.observe(element)
		return () => observer.disconnect()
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

	const label = $derived.by(() => {
		if (kind === 'table') return 'Markdown Table'
		if (!language) return 'Plain Text'
		return LANGUAGE_NAMES[language.toLowerCase()] ?? language.toUpperCase()
	})
</script>

<div class="markdown-block" class:is-expanded={expanded}>
	<div class="markdown-block-head">
		<button
			type="button"
			class="markdown-block-title"
			aria-expanded={expanded}
			aria-label={overflowing ? t('kit.markdown.toggle') : label}
			onclick={toggle}
		>
			<span class="markdown-block-label">{label}</span>
			{#if overflowing}
				<Icon name={expanded ? 'chevron-up' : 'chevron-down'} size={12} />
			{/if}
		</button>
		<button
			type="button"
			class="markdown-block-copy"
			aria-label={copied ? t('kit.markdown.copied') : t('kit.markdown.copy')}
			title={copied ? t('kit.markdown.copied') : t('kit.markdown.copy')}
			onclick={copy}
		>
			<Icon name={copied ? 'check' : 'copy'} size={13} />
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
			title={expanded ? t('common.collapse') : t('common.expand')}
			onclick={toggle}
		>
			<Icon name={expanded ? 'chevron-up' : 'chevron-down'} size={14} />
		</button>
	{/if}
</div>
