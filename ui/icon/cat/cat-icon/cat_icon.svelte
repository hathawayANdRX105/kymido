<script lang="ts">
	// 猫咪矢量组件独立于 Lucide 图标目录，导航栏与品牌标记共享同一套猫形。
	// 每只猫有两种画法：默认实心形（solid），传 `solid={false}` 用线稿（outline）。
	import { CAT_PATHS } from './cat_paths.js'
	import { Tween, prefersReducedMotion } from 'svelte/motion'
	import { cubicOut } from 'svelte/easing'

	let { name, size = 16, solid = true, animateOnView = false, interactive = true, hover = true, class: className, ...rest }: {
		name: string
		size?: number
		/// 实心形（缺省）；false 换线稿。
		solid?: boolean
		animateOnView?: boolean
		interactive?: boolean
		/** 悬停/聚焦是否播放动画；false 时只在点击后播放。 */
		hover?: boolean
		class?: string
	} = $props()

	const cat = $derived(CAT_PATHS[name])
	const shapes = $derived(cat ? (solid ? cat.solid : cat.outline) : undefined)
	const restPose = { lift: 0, angle: 0, scale: 1, sparkle: 0.75 }
	const pose = new Tween(restPose, { easing: cubicOut })

	// 动效绑定到实际交互容器，兼容按钮内 SVG 禁止指针事件的约定。
	function animateCat(node: SVGSVGElement) {
		if (!interactive) return
		const owner = node.closest('button, a, [data-cat-motion]') ?? node
		const reducedMotion = prefersReducedMotion.current
		let disposed = false
		let generation = 0

		async function play() {
			if (reducedMotion) return
			const current = ++generation
			const angle = name === 'cat-relay' ? -9 : name === 'cat-tavern' ? 10 : -6

			await pose.set({ lift: 1, angle: -angle / 2, scale: 0.94, sparkle: 0.4 }, { duration: 90 })
			if (disposed || current !== generation) return
			await pose.set({ lift: -2, angle, scale: 1.06, sparkle: 1 }, { duration: 200 })
			if (disposed || current !== generation) return
			await pose.set(restPose, { duration: 330 })
		}

		if (hover) {
			owner.addEventListener('pointerenter', play)
			owner.addEventListener('focusin', play)
		}
		owner.addEventListener('click', play)
		const observer = animateOnView && !reducedMotion ? new IntersectionObserver((entries) => {
			if (entries.some((entry) => entry.isIntersecting)) {
				void play()
				observer?.disconnect()
			}
		}, { threshold: 0.7 }) : null
		observer?.observe(node)

		return () => {
			disposed = true
			generation += 1
			owner.removeEventListener('pointerenter', play)
			owner.removeEventListener('focusin', play)
			owner.removeEventListener('click', play)
			observer?.disconnect()
			void pose.set(restPose, { duration: 0 })
		}
	}
</script>

{#if shapes}
	<svg
		xmlns="http://www.w3.org/2000/svg"
		width={size}
		height={size}
		viewBox="0 0 32 32"
		fill="none"
		class={className}
		aria-hidden="true"
		focusable="false"
		data-cat-icon={name}
		data-cat-variant={solid ? 'solid' : 'outline'}
		{@attach animateCat}
		{...rest}
	>
		<!-- 归位与动效分层：外层按 center 平移一次（SVG transform 属性，
			作用于用户坐标，不受 transform-origin 影响），内层只承担 pose 动画。 -->
		<g transform={`translate(${cat?.center?.[0] ?? 0} ${cat?.center?.[1] ?? 0})`}>
			<g class="cat-art" style:transform={`translateY(${pose.current.lift}px) rotate(${pose.current.angle}deg) scale(${pose.current.scale})`}>
				{#each shapes as shape, index (index)}
					{@const accentClass = shape.accent ? `cat-accent cat-accent-${name.slice(4)}` : undefined}
					<path
						d={shape.d}
						fill={shape.fill ? 'currentColor' : 'none'}
						fill-rule={shape.rule ? 'evenodd' : undefined}
						stroke={shape.fill ? 'none' : 'currentColor'}
						stroke-width={shape.fill ? undefined : shape.width}
						stroke-linecap={shape.fill ? undefined : 'round'}
						stroke-linejoin={shape.fill ? undefined : 'round'}
						class={accentClass}
						style:opacity={shape.accent ? pose.current.sparkle : undefined}
					/>
				{/each}
			</g>
		</g>
	</svg>
{/if}

<style>
	.cat-art { transform-box: fill-box; transform-origin: 50% 65%; }
	.cat-accent {
		pointer-events: none;
	}
	.cat-accent-forum { stroke: var(--home-accent-forum); }
	.cat-accent-tavern { stroke: var(--home-accent-tavern); }
	.cat-accent-harness { stroke: var(--home-accent-harness); }
	.cat-accent-admin { stroke: var(--accent-text); }
</style>
