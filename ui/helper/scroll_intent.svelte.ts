import { cubicInOut } from 'svelte/easing'
import { prefersReducedMotion, Tween } from 'svelte/motion'

export type ScrollDirection = 'up' | 'down' | null

/** 视口与边缘的距离小于该值即视为“已到顶 / 已到底”。 */
export const EDGE_THRESHOLD = 24
const DIRECTION_THRESHOLD = 10
const EDGE_GUARD = 64
/** Leave only after moving beyond the 10px hysteresis band. */
const EDGE_EXIT = EDGE_GUARD + DIRECTION_THRESHOLD

/**
 * 滚动意图：方向、顶底保护带与上下浮层共用的可见性。
 *
 * 过去顶部与底部分别由 `headerVisible`（向上滚隐藏）与 `dockVisible`
 * （向下滚隐藏）推导，两者永不同显同隐。现在只剩一个 `chromeVisible`：
 * 到顶、到底、不可滚动或正在向上滚时成立，向下滚时让位——顶部与底部
 * 因此天然同步，区域组件只消费结论，不再各自判断方向。
 */
export class ScrollIntent {
	direction = $state<ScrollDirection>(null)
	#anchor = 0
	// 保护标志必须是响应式 source：atTop/atBottom 是 $derived，
	// 普通私有字段变化不会使 derived 失效（会读到陈旧值）。
	#topProtected = $state(true)
	#bottomProtected = $state(false)
	#nonScrollable = $state(true)

	/** 顶部保护带：<=64px 进入，>74px 退出；不可滚动页面同样成立。 */
	readonly atTop = $derived(this.#topProtected || this.#nonScrollable)
	/** 底部保护带：距底 <=64px 进入，>74px 退出；不可滚动页面同样成立。 */
	readonly atBottom = $derived(this.#bottomProtected || this.#nonScrollable)

	/** 上下浮层共用的可见性：到顶、到底、不可滚动，或正在向上滚。 */
	readonly chromeVisible = $derived(
		this.atTop || this.atBottom || this.direction !== 'down',
	)

	reset(top: number) {
		this.#nonScrollable = true
		this.#topProtected = true
		this.#bottomProtected = false
		this.direction = null
		this.#anchor = Math.max(0, top)
	}

	update(top: number, max: number) {
		if (max <= 0) return this.reset(0)
		this.#nonScrollable = false
		// 弹性越界安全钳制到 [0, max]。
		const y = Math.min(Math.max(0, top), max)
		// 边缘保护带：<=64px 进入，离开需超过 74px；避免边界微动切换栏位。
		// 保护只影响浮层可见性，不伪造方向、不触碰视口尺寸或 scrollTop。
		if (y <= EDGE_GUARD) this.#topProtected = true
		else if (y > EDGE_EXIT) this.#topProtected = false
		const fromBottom = max - y
		if (fromBottom <= EDGE_GUARD) this.#bottomProtected = true
		else if (fromBottom > EDGE_EXIT) this.#bottomProtected = false
		// 方向与保护带解耦，始终反映真实位移：阈值 10px 自最近一次
		// 方向极值（锚点）起算，锚点跟随被接受的方向延续；±1–8px
		// 的反向抖动被过滤，连续同向移动则重新锚定。
		if (this.direction === 'down') {
			if (y >= this.#anchor) this.#anchor = y
			else if (this.#anchor - y >= DIRECTION_THRESHOLD) {
				this.direction = 'up'
				this.#anchor = y
			}
		} else if (this.direction === 'up') {
			if (y <= this.#anchor) this.#anchor = y
			else if (y - this.#anchor >= DIRECTION_THRESHOLD) {
				this.direction = 'down'
				this.#anchor = y
			}
		} else if (y - this.#anchor >= DIRECTION_THRESHOLD) {
			this.direction = 'down'
			this.#anchor = y
		} else if (this.#anchor - y >= DIRECTION_THRESHOLD) {
			this.direction = 'up'
			this.#anchor = y
		}
	}
}

/** 浮层让位补间：让位比回位更快，回位时留出自下而上的余韵。 */
export function scrollPresence(visible: () => boolean) {
	return Tween.of(() => (visible() ? 1 : 0), {
		duration: () => (prefersReducedMotion.current ? 0 : visible() ? 260 : 120),
		easing: cubicInOut,
	})
}
