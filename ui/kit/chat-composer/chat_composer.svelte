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
     玻璃质感：半透明底 + backdrop blur，再由 .composer-glass 的渐变与上缘
     高光补出「一片磨砂玻璃」，而不是实心卡片。 -->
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
			onfocus={() => {
				focused = true
				onfocuschange?.(true)
			}}
			onblur={() => {
				focused = false
				onfocuschange?.(false)
			}}
			onkeydown={onkeydown}
			rows={1}
			class="h-8 max-h-44 min-h-0 w-full overflow-x-hidden overflow-hidden [scrollbar-width:none] [&::-webkit-scrollbar]:hidden resize-none border-0 bg-transparent px-4 py-1 text-[0.95rem] leading-6 text-foreground shadow-none outline-none field-sizing-fixed hover:border-0 hover:shadow-none light:hover:border-0 light:hover:shadow-none focus-visible:border-0 focus-visible:shadow-none focus-visible:ring-0 light:focus-visible:border-0 light:focus-visible:shadow-none disabled:bg-transparent disabled:opacity-70 dark:bg-transparent dark:disabled:bg-transparent"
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

	/* 玻璃表面：磨砂玻璃不是「一块半透明的卡片底」——深色主题下
	   --card 与 --background 几乎同色，单靠卡片底只会得到一块平板。
	   真正的玻璃靠三件事：透出并模糊背后的内容（backdrop blur + saturate）、
	   上缘一条细亮边（光线在玻璃边缘的反射）、以及自上而下的极淡提亮。
	   class 由父层以 prop 传入（不经 Svelte 作用域），因此写成 :global。
	   不写 will-change —— 会新建 backdrop root 让自身的 backdrop-filter 失效。 */
	:global(.composer-glass) {
		position: relative;
		/* 底色用极低的 alpha：让背后内容真正透上来，而不是盖一层实色。 */
		background-color: color-mix(in srgb, var(--card) 42%, transparent);
		background-image:
			/* 上缘高光：玻璃边缘的反光，2px 内衰减掉。 */
			linear-gradient(
				to bottom,
				color-mix(in srgb, var(--foreground) 18%, transparent) 0,
				color-mix(in srgb, var(--foreground) 7%, transparent) 2px,
				transparent 3px
			),
			/* 自上而下极淡提亮，模拟光从上方掠过玻璃。 */
			linear-gradient(
				to bottom,
				color-mix(in srgb, var(--foreground) 9%, transparent) 0%,
				transparent 45%
			);
		-webkit-backdrop-filter: blur(24px) saturate(180%) brightness(1.05);
		backdrop-filter: blur(24px) saturate(180%) brightness(1.05);
	}
	/* 浅色主题：上面那两层「提亮」用的是 --foreground，深色下它是近白，
	   到了白天就变成近黑——整块玻璃被压成上灰下白。这里换成白光高光 +
	   极淡的底部阴影，浅色下才有玻璃的体积感。 */
	:global([data-theme='light']) :global(.composer-glass) {
		background-color: color-mix(in srgb, var(--card) 72%, transparent);
		background-image:
			/* 上缘高光：白色反光，比深色主题更亮一档。 */
			linear-gradient(
				to bottom,
				rgb(255 255 255 / 0.95) 0,
				rgb(255 255 255 / 0.5) 2px,
				transparent 3px
			),
			/* 底部极淡的一层阴影，给玻璃一点体积。 */
			linear-gradient(
				to bottom,
				transparent 42%,
				color-mix(in srgb, var(--foreground) 4%, transparent) 100%
			);
		-webkit-backdrop-filter: blur(24px) saturate(160%);
		backdrop-filter: blur(24px) saturate(160%);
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
		color: color-mix(in oklab, var(--muted-foreground) 85%, transparent);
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
		color: color-mix(in oklab, var(--muted-foreground) 85%, transparent);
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
