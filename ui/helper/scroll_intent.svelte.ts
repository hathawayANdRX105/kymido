import { cubicInOut } from 'svelte/easing'
import { prefersReducedMotion, Tween } from 'svelte/motion'

export type ScrollDirection = 'up' | 'down' | null

const DIRECTION_THRESHOLD = 10
const EDGE_GUARD = 64
/** Leave only after moving beyond the 10px hysteresis band. */
const EDGE_EXIT = EDGE_GUARD + DIRECTION_THRESHOLD

export class ScrollIntent {
	direction = $state<ScrollDirection>(null)
	#anchor = 0
	// 保护标志必须是响应式 source：headerVisible/dockVisible 是 $derived，
	// 普通私有字段变化不会使 derived 失效（会读到陈旧值）。
	#topProtected = $state(true)
	#bottomProtected = $state(false)
	#nonScrollable = $state(true)

	/**
	 * 顶部保护带在 <=64px 进入、>74px 退出；不可滚动页面时顶栏也可见。
	 * 其余位置由滚动方向决定（向上隐藏，向下或静止可见）。
	 */
	readonly headerVisible = $derived(this.#topProtected || this.#nonScrollable || this.direction !== 'up')
	/** Dock 的底部保护带同样在 <=64px 进入、>74px 退出；向下滚动时隐藏。 */
	readonly dockVisible = $derived(this.#bottomProtected || this.#nonScrollable || this.direction !== 'down')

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
		// 保护只影响栏位可见性，不伪造方向、不触碰视口尺寸或 scrollTop。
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

export function scrollPresence(visible: () => boolean) {
	return Tween.of(() => (visible() ? 1 : 0), {
		duration: () => (prefersReducedMotion.current ? 0 : visible() ? 260 : 120),
		easing: cubicInOut,
	})
}