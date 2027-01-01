<script lang="ts">
	// 聊天输入框。
	// 自动增高，Enter 发送，Shift+Enter 换行。
	// 控件使用 kit 的 Textarea 与 Button，页面不重复实现输入框三态。
	import { ComposerBeam } from '$kit/beam/index.js'
	import { tick, type Snippet } from 'svelte'
	import { Button } from '$kit/button/index.js'
	import { ActionIcon } from '$ui/icon/index.js'
	import { Textarea } from '$kit/textarea/index.js'
	import { formatKey, t } from '$i18n/index.svelte.js'

	// 属性：运行态、提交/取消回调与上下工具槽。
	let {
		running,
		onsubmit,
		oncancel,
		toolbar = null,
		topbar = null,
		onfocuschange = null,
	}: {
		running: boolean
		onsubmit: (text: string) => void
		oncancel: () => void
		/// 底部工具行右侧的页面级控件（例如模型菜单）。
		toolbar?: Snippet | null
		/// 输入框上方的页面级控件（附件、文档等），可换行。
		topbar?: Snippet | null
		/// 输入框聚焦变化：页面可据此在打字期间让底部区域保持可见。
		onfocuschange?: ((focused: boolean) => void) | null
	} = $props()

	// 状态：草稿、聚焦态、输入框引用与估算的 token 数。
	let draft = $state('')
	let focused = $state(false)
	let textarea = $state<HTMLTextAreaElement | null>(null)
	let tokenCount = $derived(Math.ceil(draft.trim().length / 4))

	// 输入框自动增高：一行 32px 起，最多七行的 176px；超过后直接切换 DOM 溢出类显示滚动条。
	const MIN_TEXTAREA_HEIGHT = 32
	const MAX_TEXTAREA_HEIGHT = 176
	const SCROLLBAR_HIDDEN_CLASSES = ['overflow-hidden', '[scrollbar-width:none]', '[&::-webkit-scrollbar]:hidden']
	$effect(() => {
		void draft
		const input = textarea
		if (!input) return
		input.style.height = 'auto'
		const contentHeight = input.scrollHeight
		const next = Math.min(Math.max(contentHeight, MIN_TEXTAREA_HEIGHT), MAX_TEXTAREA_HEIGHT)
		input.style.height = `${next}px`
		const overflowing = contentHeight > MAX_TEXTAREA_HEIGHT
		for (const name of SCROLLBAR_HIDDEN_CLASSES) {
			if (overflowing) input.classList.remove(name)
			else input.classList.add(name)
		}
		if (overflowing) input.classList.add('overflow-y-auto')
		else input.classList.remove('overflow-y-auto')
	})
	const beamStateClass = $derived(
		running
			? 'shadow-[var(--composer-running-shadow)]'
			: focused
				? 'shadow-[var(--composer-focus-shadow)]'
				: 'shadow-[var(--composer-default-shadow)]',
	)

	/** 聚焦态只在这里改，保证内部状态与对外回调不会脱节。 */
	function setFocused(next: boolean): void {
		focused = next
		onfocuschange?.(next)
	}

	// 事件处理：点击 composer 空白处聚焦输入框。
	function focusTextareaFromShell(event: PointerEvent): void {
		const target = event.target
		if (!(target instanceof Element)) return
		if (!target.closest('.composer')) return
		if (target.closest('textarea, button, a, input, select, [role="button"]')) return
		event.preventDefault()
		textarea?.focus()
	}

	async function submit(): Promise<void> {
		const text = draft.trim()
		if (!text) return
		draft = ''
		onsubmit(text)
		await tick()
		textarea?.focus()
	}

	function onkeydown(event: KeyboardEvent): void {
		if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return
		event.preventDefault()
		void submit()
	}
</script>

<svelte:document onpointerdown={focusTextareaFromShell} />

<!-- Composer 固定两行：上方单行输入，下方单行操作栏。 -->
<!-- Composer 三态（边框环用 inset shadow 绘制，不占布局，beam 与内容同尺寸）：
     1 默认：深色 line-layout 细环、无 beam/阴影；浅色 line-layout 细环 + composer-default-shadow（较深小阴影），无 beam。
     2 聚焦：深色 line-hover 环 + 慢速 beam + 阴影；浅色无可见环，composer-focus-shadow + 慢速彩虹 beam。
     3 运行：深色 line-focus 环 + 快速 beam + 阴影；浅色无可见环，composer-running-shadow + 快速彩虹 beam。
     浅色阴影从默认到运行逐级变浅变大且整体保持轻量，上/左/右轻微扩散、下方最多；
     背景与边框环都画在 beam wrapper 上，避免 2px 缩进或接缝。
     表面不是实心卡片：.composer-glass 用半透明卡片底 + 上缘高光 + 自上而下
     的极淡渐变做出体积感，不做 backdrop 模糊，背后交给底部渐隐带。 -->
<ComposerBeam
	{running}
	{focused}
	class="composer-beam composer-glass rounded-2xl {beamStateClass}"
>
	<div class="composer flex flex-col rounded-2xl">
		{#if topbar}
			<div class="flex min-w-0 flex-wrap items-center gap-1.5 px-2.5 pt-2">
				{@render topbar()}
			</div>
		{/if}
		<!-- 输入框自身不画 ring 或悬停/聚焦阴影，外围反馈由 .composer 与 ComposerBeam 承担。 -->
		<!-- 旧 placeholder 的颜文字，保留备查（码点为准）：
		     \u208D\u02C4\u00B7\u0348\u0F1D\u00B7\u0348\u02C4\u208E\u25DE \u0311\u0311
		     即：₍˄·͈༝·͈˄₎◞ ̑̑ -->
		<Textarea
			beam={false}
			bind:ref={textarea}
			bind:value={draft}
			onfocus={() => setFocused(true)}
			onblur={() => setFocused(false)}
			onkeydown={onkeydown}
			rows={1}
			class="h-8 max-h-44 min-h-0 w-full overflow-x-hidden overflow-hidden [scrollbar-width:none] [&::-webkit-scrollbar]:hidden resize-none border-0 bg-transparent px-4 py-1 text-[0.95rem] leading-6 text-foreground shadow-none outline-none placeholder:text-muted-foreground field-sizing-fixed hover:border-0 hover:shadow-none light:hover:border-0 light:hover:shadow-none focus-visible:border-0 focus-visible:shadow-none focus-visible:ring-0 light:focus-visible:border-0 light:focus-visible:shadow-none disabled:bg-transparent disabled:opacity-70 dark:bg-transparent dark:disabled:bg-transparent"
			placeholder={t('kit.chat.composer.placeholder')}
			aria-label={t('kit.chat.composer.placeholder')}
		/>

		<!-- 底部工具行：左侧计数，右侧模型菜单与回车/停止 -->
		<div class="flex w-full items-center justify-between gap-3 px-2.5 pb-2">
			<div class="flex min-w-0 items-center gap-2 pl-1.5">
				{#if tokenCount > 0}
					<span class="token-chip">
						<span class="token-dot" aria-hidden="true"></span>
						<span class="font-mono tabular-nums">
							{formatKey('kit.chat.composer.tokens', { count: tokenCount })}
						</span>
					</span>
				{/if}
			</div>
			<div class="flex shrink-0 items-center gap-1.5">
				{@render toolbar?.()}
				<!-- 取消与发送共用这一个动作键：运行态的旋转 loader 即取消入口，不再单设红色停止键。 -->
				<Button
					size="icon"
					variant="ghost"
					class="enter-button size-7 rounded-md{running ? ' is-running' : ''}"
					onclick={running ? oncancel : submit}
					disabled={!running && !draft.trim()}
					aria-label={running ? t('kit.chat.composer.running') : t('kit.chat.composer.send')}
					title={running ? t('kit.chat.composer.running') : t('kit.chat.composer.send')}
				>
					{#if running}
						<ActionIcon name="loader" size={15} class="animate-spin" />
					{:else}
						<ActionIcon name="corner-down-left" size={15} />
					{/if}
				</Button>
			</div>
		</div>
	</div>
</ComposerBeam>

<style>

	/* 表面：一块半透明卡片底 + 上缘细亮边 + 自上而下极淡提亮。
	   不再做 backdrop 模糊——模糊已撤销，背后交给底部渐隐带处理；
	   底色比之前更实（84%），因为背后那层被渐隐带压暗/提亮后不再被抹平，
	   透太多会让底下的内容直接穿过输入区，盖住字。
	   class 传给子组件 ComposerBeam 渲染，不在本组件作用域内，因此写成 :global。 */
	:global(.composer-glass) {
		position: relative;
		background-color: color-mix(in srgb, var(--card) 84%, transparent);
		background-image:
			/* 上缘高光：边缘的反光，2px 内衰减掉。 */
			linear-gradient(
				to bottom,
				color-mix(in srgb, var(--foreground) 18%, transparent) 0,
				color-mix(in srgb, var(--foreground) 7%, transparent) 2px,
				transparent 3px
			),
			/* 自上而下极淡提亮。 */
			linear-gradient(
				to bottom,
				color-mix(in srgb, var(--foreground) 9%, transparent) 0%,
				transparent 45%
			);
	}
	/* 浅色主题：--foreground 在白天是近黑，上面那两层「提亮」会变成压暗；
	   换成白光高光 + 极淡的底部阴影，浅色下才有体积感。 */
	:global([data-theme='light']) :global(.composer-glass) {
		background-color: color-mix(in srgb, var(--card) 90%, transparent);
		background-image:
			/* 上缘高光：白色反光。 */
			linear-gradient(
				to bottom,
				rgb(255 255 255 / 0.95) 0,
				rgb(255 255 255 / 0.5) 2px,
				transparent 3px
			),
			/* 底部极淡的一层阴影，给表面一点体积。 */
			linear-gradient(
				to bottom,
				transparent 42%,
				color-mix(in srgb, var(--foreground) 4%, transparent) 100%
			);
	}

	.composer {
		position: relative;
	}

	.token-chip {
		display: inline-flex;
		align-items: center;
		gap: 0.375rem;
		height: 1.125rem;
		padding: 0 0.5rem;
		border: 1px solid color-mix(in oklab, var(--line-layout) 55%, transparent);
		border-radius: 999px;
		background: color-mix(in oklab, var(--muted) 28%, transparent);
		color: var(--foreground);
		font-size: 0.65rem;
		line-height: 1;
		white-space: nowrap;
	}

	.token-dot {
		width: 0.3rem;
		height: 0.3rem;
		border-radius: 999px;
		background: var(--accent-blue);
		box-shadow: 0 0 6px color-mix(in oklab, var(--accent-blue) 70%, transparent);
	}
	.composer :global(.enter-button) {
		color: var(--foreground);
		transition:
			color 150ms ease,
			background-color 150ms ease,
			opacity 150ms ease;
	}

	.composer :global(.enter-button:hover:not(:disabled)) {
		color: var(--foreground);
	}

	.composer :global(.enter-button:disabled:not(.is-running)) {
		opacity: 0.35;
	}

	/* 运行中不禁用该键：loader 是可点的取消入口；禁用的淡出规则只属于空草稿的发送态。 */
	.composer :global(.enter-button.is-running) {
		opacity: 1;
	}

</style>
