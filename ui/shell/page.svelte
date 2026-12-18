<script lang="ts">
	// Page —— 惰性页面挂载：导航规约保持每个条目一次动态 import，
	// 路由只解析当前激活的条目，其余页面不会被拉取（与 Rust 侧按 id
	// 查表构造面板的惰性契约一致）。组件变量名必须首字母大写，
	// 小写标签会被编译成普通 HTML 元素。
	import { onDestroy, tick, untrack } from 'svelte'
	import { fade } from 'svelte/transition'
	import { Tween } from 'svelte/motion'
	import { cubicOut } from 'svelte/easing'
	import type { Component } from 'svelte'
	import { t } from '$i18n/index.svelte.js'
	import { animatePageBlocks } from './page_block_entrance.js'
	import type { PageModule } from '$router/nav.js'

	type PageLoader = () => Promise<PageModule>

	let {
		skeleton,
		loader,
		loading,
		onSettled,
	}: {
		/** 页面骨架（导航条目静态持有）：懒加载窗口从第一帧就渲染它。 */
		skeleton?: Component
		loader: PageLoader
		loading: boolean
		// 挂载成功或失败时回传自身的 loader 引用，方便外壳核对是否仍是当前目标页。
		onSettled?: (ok: boolean, loader: PageLoader) => void
	} = $props()

	// 每个 loader 独占一个 await 边界：按 loader 身份重新 key 会先卸载旧边界
	// 及其挂载回执，再挂载新边界，避免迟到的分枝误报为当前页。
	let pending = $state<Promise<PageModule> | null>(null)
	let skeletonVisible = $state(true)
	let pageReady = $state(false)
	let layout = $state<PageModule['layout']>()
	let skeletonGeneration = 0
	let skeletonLeaveTimer = 0
	let stageElement = $state<HTMLDivElement | undefined>()
	let entranceGeneration = 0
	let contentRevealed = $state(false)
	let contentElement = $state<HTMLDivElement | undefined>()
	let blockEntranceCleanup: (() => void) | null = null
	const reduceMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
	let reducedMotion = $state(reduceMotionQuery.matches)

	function updateMotionPreference() {
		reducedMotion = reduceMotionQuery.matches
	}


	// 骨架入场：淡入的同时从轻微模糊与下移中归位，用 svelte/motion 的 Tween
	// 与页面内容的 block entrance 同一套缓动。
	const skeletonEntrance = new Tween(0, { easing: cubicOut })
	// 骨架片段会随导航状态重挂载：入场只对每个 await 边界播放一次，
	// 同一段加载里的重挂载不再重置动画，避免「消失再出现」的闪烁。
	let animatedFor: Promise<PageModule> | null | undefined = undefined
	// 不从全透明开始：起点保留 35% 不透明度，归位过程是持续的淡入而不是
	// 一帧「闪」出来。
	let skeletonStyle = $derived(
		`opacity: ${0.35 + skeletonEntrance.current * 0.65}; transform: translate3d(0, ${(1 - skeletonEntrance.current) * 8}px, 0) scale(${0.995 + skeletonEntrance.current * 0.005}); will-change: opacity, transform;`,
	)

	function skeletonEntranceAttach(): void {
		if (animatedFor === pending) return
		animatedFor = pending
		void skeletonEntrance.set(0, { duration: 0 })
		void skeletonEntrance.set(1, { duration: reducedMotion ? 0 : 420 })
	}
	reduceMotionQuery.addEventListener('change', updateMotionPreference)
	onDestroy(() => reduceMotionQuery.removeEventListener('change', updateMotionPreference))

	onDestroy(() => {
		entranceGeneration++
		clearTimeout(skeletonLeaveTimer)
		blockEntranceCleanup?.()
		blockEntranceCleanup = null
	})
	// loader 可能同步抛错而非返回 rejected promise；统一转为 rejected，
	// 确保 await 块总能落入失败分支。
	function start(target: PageLoader): Promise<PageModule> {
		try {
			return target()
		} catch (error) {
			return Promise.reject(error)
		}
	}

	$effect(() => {
		const target = loader
		const generation = ++skeletonGeneration
		// 只读取、不依赖：contentElement 随页面重挂载而变化，作为依赖会造成
		//「effect 重跑 → 新的 pending → 页面重挂载」的无限循环。
		skeletonShownAt = performance.now()
		untrack(() => {
			if (stageElement) stageElement.style.minHeight = ''
			// 退场中的旧内容脱离文档流：与新页面同时入流会把舞台高度叠加起来。
			contentElement?.classList.add('page-content-leaving')
		})
		skeletonVisible = true
		contentRevealed = false
		pageReady = false
		layout = undefined
		entranceGeneration++
		blockEntranceCleanup?.()
		blockEntranceCleanup = null
		const next = start(target)
		pending = next
		void next.then(
			(mod) => {
				if (generation !== skeletonGeneration) return
				layout = mod.layout
				pageReady = true
			},
			() => {
				if (generation === skeletonGeneration) pageReady = true
			},
		)
		return () => {
			skeletonGeneration++
		}
	})

	// 加载期间冻结舞台高度：进入加载时记一次当前高度并固定，骨架填满它，
	// 不再随内容增长而变化；下段导航开始时才重新取值。
	let frozenFor = -1
	$effect(() => {
		if (!loading || !stageElement) return
		if (frozenFor === skeletonGeneration) return
		frozenFor = skeletonGeneration
		stageElement.style.minHeight = `${stageElement.getBoundingClientRect().height}px`
	})

	// 骨架最短可见时长：太快会像闪了一下，280ms 落在可感知的 200-350ms 区间。
	const SKELETON_MIN_MS = 280
	let skeletonShownAt = 0

	// 页面代码块就绪后揭示，但骨架至少显示 SKELETON_MIN_MS：
	// 数据加载由页面内部的组件骨架（SkeletonScope）承接，
	// 导航胶囊/curtain 的保持时间只影响外壳提示，不再压住内容。
	let revealedFor = -1
	$effect(() => {
		if (!pageReady) return
		if (revealedFor === skeletonGeneration) return
		revealedFor = skeletonGeneration
		const boundary = skeletonGeneration
		const wait = Math.max(0, SKELETON_MIN_MS - (performance.now() - skeletonShownAt))
		const holdTimer = window.setTimeout(() => {
			if (boundary !== skeletonGeneration) return
			revealContent()
		}, wait)
		return () => clearTimeout(holdTimer)
	})

	function revealContent(): void {
		const generation = ++entranceGeneration
		void tick().then(() => {
			if (generation !== entranceGeneration || !contentElement) return
			blockEntranceCleanup?.()
			blockEntranceCleanup = animatePageBlocks(contentElement, { reducedMotion })
			contentRevealed = true
			// 交叉淡化：内容入场开始后再撤骨架，避免两者之间露出一帧空白。
			skeletonLeaveTimer = window.setTimeout(() => {
				if (generation === entranceGeneration) skeletonVisible = false
			}, 150)
		})
	}

	// 键控边界保证回执身份即当前挂载的页面；推迟一个宏任务让子页面的
	// onMount（启动请求）先发出，避免“请求未发先就绪”的竞态。
	function attachReady(
		settled?: (ok: boolean, target: PageLoader) => void,
		target?: PageLoader,
	) {
		return () => {
			const id = setTimeout(() => {
				if (target) settled?.(true, target)
			}, 0)
			return () => clearTimeout(id)
		}
	}

	function attachFail(
		settled?: (ok: boolean, target: PageLoader) => void,
		target?: PageLoader,
	) {
		return () => {
			if (target) settled?.(false, target)
		}
	}
</script>

{#snippet pageSkeleton()}
	<div
		class="page-skeleton"
		out:fade={{ duration: reducedMotion ? 0 : 120 }}
		role="status"
		aria-live="polite"
		aria-label={t('shell.page.loading')}
		style={skeletonStyle}
		{@attach skeletonEntranceAttach}
	>
		{#if skeleton}
			{@const SkeletonView = skeleton}
			<SkeletonView />
		{/if}
	</div>
{/snippet}

<div bind:this={stageElement} class="page-stage" data-page-layout={layout} aria-busy={loading || skeletonVisible || !pending}>
	{#if !pending}
		{@render pageSkeleton()}
	{/if}
	{#if pending}
		{#key pending}
			{#await pending}
				{@render pageSkeleton()}
			{:then mod}
				{@const Page = mod.default}
				{#if skeletonVisible}
					{@render pageSkeleton()}
				{/if}
				<div
					bind:this={contentElement}
					class="page-content"
					out:fade|global={{ duration: reducedMotion ? 0 : 140 }}
					style:visibility={contentRevealed ? 'visible' : 'hidden'}
					aria-hidden={!contentRevealed}
					inert={!contentRevealed}
					{@attach attachReady(onSettled, loader)}
				>
					<Page />
				</div>
			{:catch}
				{#if loading || skeletonVisible}
					{@render pageSkeleton()}
				{/if}
				<div class="page-failed" role="alert" {@attach attachFail(onSettled, loader)}>
					{t('shell.page.failed')}
				</div>
			{/await}
		{/key}
	{/if}
</div>

<style>
	.page-stage {
		position: relative;
		min-height: 50vh;
	}
	@media (min-width: 768px) {
		.page-stage {
			min-height: calc(100svh - var(--header-height) - 5rem);
		}
	}
	.page-content {
		display: block;
		min-height: 100%;
	}
	/* 加载中内容隐藏但仍占布局，数据流入时高度持续增长会让整页抖动；
	   隐藏期间移出文档流，骨架独占舞台，揭示时再回到正常流。 */
	.page-content[aria-hidden='true'],
	:global(.page-content-leaving) {
		position: absolute;
		inset-inline: 0;
		top: 0;
		min-height: 0;
	}
	/* 填满可用高度，但让超出内容透传到外层 main pane 滚动。 */
	.page-stage[data-page-layout='fill'],
	.page-stage[data-page-layout='fill'] .page-content {
		height: 100%;
		min-height: 0;
		overflow: visible;
	}
	.page-skeleton {
		position: absolute;
		inset: 0;
		/* Main-pane skeleton stays visible even when a rail switch runs the
		   static curtain; the capsule remains above it. */
		z-index: 110;
		/* 骨架背景显式跟随主题：白天白底、黑夜深底，不依赖下层内容。 */
		background: var(--background);
		display: flex;
		flex-direction: column;
		gap: 1rem;
	}
	.page-skeleton :global(.page-skeleton-content) {
		min-height: 100%;
	}
	.page-failed {
		display: flex;
		align-items: center;
		justify-content: center;
		min-height: 40vh;
		padding: 1rem;
		color: var(--destructive, currentColor);
		text-align: center;
	}
</style>