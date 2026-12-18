<script lang="ts">
	// Dock：悬浮胶囊的画布层（不含业务）。
	//
	// 只负责外观：gooey 表面滤镜、跟随悬停/聚焦项的轮廓凸起（bump）、标记当前
	// 项的圆盘。子项与"激活"的含义由调用方给；本组件不知道 key 代表什么。
	// 表面只挂一个 bump，弹向悬停项；圆盘沿同一条轨道滑动。
	import { onMount } from 'svelte'
	import { cn } from '$helper/utils.js'
	import { DockState, provideDock } from './dock_state.svelte.js'
	import { bumpDiameter, discDiameter } from './dock_metrics.js'
	import type { Snippet } from 'svelte'

	let {
		label,
		activeKey = null,
		class: className,
		children,
	}: {
		/** 工具栏的无障碍名称。 */
		label: string
		/** 圆盘要标记的子项 key；null 表示不显示圆盘。 */
		activeKey?: string | null
		class?: string
		children: Snippet
	} = $props()

	const dock = new DockState()
	provideDock(dock)
	// 每个实例用独立的 filter id，避免两个 dock 共用同一轮廓。
	const uid = $props.id()
	const filterId = `dock-contour-${uid}`

	// 轮廓尺寸按 rem 换算（./dock_metrics.ts）：写死 px 会在 root font-size 非 16px
	// 时让圆盘/凸起与子项、胶囊脱节。换算基准由 measureAll 一并测出。

	// 子项中心来自 DOM 实测；窗口尺寸、字号设置、子项集合变化后重测一次。
	// 胶囊本身全是 rem 尺寸，root font-size 一变它的盒子就变，ResizeObserver
	// 因此兼任字号变化的探针——只有 window resize 监听不到纯字号变化。
	let layoutTick = $state(0)
	onMount(() => {
		const onResize = () => (layoutTick += 1)
		window.addEventListener('resize', onResize)
		return () => window.removeEventListener('resize', onResize)
	})
	$effect(() => {
		const el = dock.root
		if (!el) return
		const observer = new ResizeObserver(() => (layoutTick += 1))
		observer.observe(el)
		return () => observer.disconnect()
	})

	// 测量集中在 effect 里做一次，派生只读缓存（派生里读布局会反复强制回流）。
	$effect(() => {
		void layoutTick
		void dock.items.size
		dock.measureAll()
	})

	const bump = $derived(dock.marker(dock.focusKey) ?? dock.marker(activeKey))
	const disc = $derived(dock.marker(activeKey))

	const bumpSize = $derived(bump ? bumpDiameter(bump.size, dock.unitPx) : 0)
	const discSize = $derived(disc ? discDiameter(disc.size, dock.unitPx) : 0)
</script>

<!-- 用 group 而不是 toolbar：这里没有 roving tabindex 与方向键导航，
	声明 toolbar 会向读屏承诺不存在的键盘语义。 -->
<div class={cn('dock', className)} role="group" aria-label={label} bind:this={dock.root}>
	<svg class="dock-defs" aria-hidden="true">
		<defs>
			<filter
				id={filterId}
				x="-25%"
				y="-80%"
				width="150%"
				height="260%"
				color-interpolation-filters="sRGB"
			>
				<feGaussianBlur in="SourceAlpha" stdDeviation="5" result="blur" />
				<feColorMatrix
					in="blur"
					type="matrix"
					values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 20 -10"
					result="goo"
				/>
				<feComposite in="SourceGraphic" in2="goo" operator="in" result="fill" />
				<feMorphology in="goo" operator="dilate" radius="1" result="grown" />
				<feFlood class="dock-outline" result="borderColor" />
				<feComposite in="borderColor" in2="grown" operator="in" result="border" />
				<feComposite in="fill" in2="border" operator="over" />
			</filter>
		</defs>
	</svg>

	<div class="dock-surface" aria-hidden="true" style:filter="url(#{filterId}) drop-shadow(var(--panel-shadow))">
		<div
			class="dock-bump"
			class:ready={bump !== null}
			style:left="{bump?.x ?? 0}px"
			style:width="{bumpSize}px"
			style:height="{bumpSize}px"
		></div>
	</div>

	<div
		class="dock-indicator"
		class:ready={disc !== null}
		style:left="{disc?.x ?? 0}px"
		style:width="{discSize}px"
		style:height="{discSize}px"
	></div>

	{@render children()}
</div>

<style>
	.dock-defs {
		position: absolute;
		width: 0;
		height: 0;
		overflow: hidden;
	}
	.dock-outline {
		flood-color: var(--border);
	}

	/* 定位锚点：底部居中，高于页面内容、低于模态框。 */
	.dock {
		position: fixed;
		left: 50%;
		bottom: calc(0.75rem + env(safe-area-inset-bottom));
		z-index: 40;
		display: flex;
		align-items: center;
		gap: 0.1875rem;
		height: 2.875rem;
		max-width: calc(100vw - 1.5rem);
		padding: 0 0.25rem;
		transform: translateX(-50%);
	}

	/* 胶囊 + 移动的 bump；gooey 滤镜把两者合成同一条轮廓。 */
	.dock-surface {
		position: absolute;
		inset: 0;
		z-index: 0;
		pointer-events: none;
	}
	.dock-surface::before {
		content: '';
		position: absolute;
		inset: 0;
		border-radius: 999px;
		background-color: var(--card);
	}
	.dock-bump {
		position: absolute;
		top: 50%;
		border-radius: 50%;
		background-color: var(--card);
		transform: translate(-50%, -50%);
		opacity: 0;
		transition:
			left 420ms cubic-bezier(0.34, 1.35, 0.64, 1),
			width 420ms cubic-bezier(0.34, 1.35, 0.64, 1),
			height 420ms cubic-bezier(0.34, 1.35, 0.64, 1),
			opacity 160ms ease;
	}
	.dock-bump.ready {
		opacity: 1;
	}

	/* 选中项圆盘：在子项之间滑动，并把图标反色。 */
	.dock-indicator {
		position: absolute;
		top: 50%;
		z-index: 0;
		border-radius: 50%;
		background-color: var(--foreground);
		transform: translate(-50%, -50%);
		opacity: 0;
		transition:
			left 420ms cubic-bezier(0.34, 1.35, 0.64, 1),
			width 420ms cubic-bezier(0.34, 1.35, 0.64, 1),
			height 420ms cubic-bezier(0.34, 1.35, 0.64, 1),
			opacity 160ms ease;
	}
	.dock-indicator.ready {
		opacity: 1;
	}
</style>