<script lang="ts">
	// 代码块 / 表格面板：顶部行（小写格式名 + 视图切换 + 复制）、可折叠主体与底部渐变展开条。
	// 由 markdown.svelte 作为 pre / table 的渲染片段使用，children 是原始内容。
	// 折叠高度用 svelte/motion 的补间动画，点击标题行或底部条都能切换。
	import { tweened } from 'svelte/motion'
	import { cubicOut } from 'svelte/easing'
	import { fade } from 'svelte/transition'
	import type { Snippet } from 'svelte'
	import { Icon } from '$ui/icon/index.js'
	import { t } from '$i18n/index.svelte.js'

	let { kind = 'code', children }: { kind?: 'code' | 'table'; children?: Snippet } = $props()

	// 折叠后的可视高度（px）。
	const COLLAPSED = 18 * 16

	// 代码块语言 → header 的单个小写英文格式名。
	const LANGUAGE_NAMES: Record<string, string> = {
		bash: 'bash',
		sh: 'shell',
		shell: 'shell',
		zsh: 'zsh',
		python: 'python',
		py: 'python',
		ts: 'typescript',
		typescript: 'typescript',
		js: 'javascript',
		javascript: 'javascript',
		json: 'json',
		jsonc: 'json',
		sql: 'sql',
		yaml: 'yaml',
		yml: 'yaml',
		md: 'markdown',
		markdown: 'markdown',
		svelte: 'svelte',
		css: 'css',
		html: 'html',
		xml: 'xml',
		diff: 'diff',
		toml: 'toml',
		ini: 'ini',
		go: 'go',
		rust: 'rust',
		zig: 'zig',
		java: 'java',
		kotlin: 'kotlin',
		c: 'c',
		cpp: 'cpp',
		csharp: 'csharp',
		ruby: 'ruby',
		php: 'php',
		text: 'text',
		txt: 'text',
		plaintext: 'text',
	}

	let target = $state<HTMLElement | null>(null)
	let fullHeight = $state(COLLAPSED)
	let overflowing = $state(false)
	let expanded = $state(false)
	let language = $state('')
	let copied = $state(false)
	// 表格默认是列表卡片视图，可切换成表格。
	let view = $state<'list' | 'table'>('list')
	const height = tweened(COLLAPSED, { duration: 280, easing: cubicOut })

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

	// 表格：把列名写到每个单元格（列表视图用），并按每列平均内容宽度分配列宽，
	// 让短列（如 g0）只占自己需要的空间。
	$effect(() => {
		if (kind !== 'table') return
		const table = target?.querySelector('table')
		if (!table) return
		const heads = [...table.querySelectorAll<HTMLTableCellElement>('thead th')]
		const labels = heads.map((th) => th.textContent?.trim() ?? '')
		const rows = [...table.querySelectorAll('tbody tr')]
		const sums = labels.map(() => 0)
		for (const row of rows) {
			;[...row.querySelectorAll('td')].forEach((cell, index) => {
				cell.setAttribute('data-label', labels[index] ?? '')
				sums[index] = (sums[index] ?? 0) + (cell.textContent ?? '').trim().length
			})
		}
		const weights = sums.map((sum, index) => {
			const average = rows.length > 0 ? sum / rows.length : 0
			return Math.min(Math.max(average, 1), 120)
		})
		const total = weights.reduce((acc, weight) => acc + weight, 0) || 1
		heads.forEach((th, index) => {
			const share = Math.round(((weights[index] ?? 0) / total) * 100)
			th.style.width = `${Math.min(60, Math.max(10, share))}%`
		})
	})

	function toggle(): void {
		if (!overflowing) return
		expanded = !expanded
		void height.set(expanded ? fullHeight : COLLAPSED)
	}

	/** 切换表格/列表：回到折叠态，让新布局重新测量。 */
	function toggleView(): void {
		view = view === 'list' ? 'table' : 'list'
		expanded = false
		void height.set(COLLAPSED)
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
		if (kind === 'table') return view === 'list' ? 'list' : 'table'
		if (!language) return 'text'
		return LANGUAGE_NAMES[language.toLowerCase()] ?? language.toLowerCase()
	})
</script>

<div class="markdown-block" class:is-expanded={expanded} class:view-list={kind === 'table' && view === 'list'}>
	<div class="markdown-block-head">
		<button type="button" class="markdown-block-title" aria-expanded={expanded} onclick={toggle}>
			{label}
		</button>
		<div class="markdown-block-actions">
			{#if kind === 'table'}
				<button
					type="button"
					class="markdown-block-action"
					aria-label={view === 'list' ? t('kit.markdown.as_table') : t('kit.markdown.as_list')}
					title={view === 'list' ? t('kit.markdown.as_table') : t('kit.markdown.as_list')}
					onclick={toggleView}
				>
					<Icon name={view === 'list' ? 'stack-2' : 'layout-grid'} size={13} />
				</button>
			{/if}
			<button
				type="button"
				class="markdown-block-action"
				aria-label={copied ? t('kit.markdown.copied') : t('kit.markdown.copy')}
				title={copied ? t('kit.markdown.copied') : t('kit.markdown.copy')}
				onclick={copy}
			>
				<Icon name={copied ? 'check' : 'copy'} size={13} />
			</button>
		</div>
	</div>
	{#if kind === 'table'}
		{#key view}
			<div
				class="markdown-table"
				bind:this={target}
				style:max-height={`${$height}px`}
				transition:fade={{ duration: 160 }}
			>
				<table>{@render children?.()}</table>
			</div>
		{/key}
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
			<Icon
				name="chevron-down"
				size={14}
				class="transition-transform duration-300 ease-out {expanded ? 'rotate-180' : ''}"
			/>
		</button>
	{/if}
</div>
