/**
 * attachMasonry — 驱动瀑布流布局的 Svelte 5 attachment。
 *
 * 工作原理（改编自 TrigenSoftware 的 @masonry-grid/vanilla）：
 * 1. MasonryLayout 渲染单位行（`grid-auto-rows: ROW_UNIT px`）并设置
 *    `align-items: start`，因此每张卡片保持其内容的自然高度，
 *    而不是拉伸到所跨的轨道。跨 N 个单位行的条目覆盖
 *    N*ROW_UNIT + (N-1)*rowGap 像素，而
 *    `rows = ceil((height + rowGap) / (ROW_UNIT + rowGap))` 能精确复现
 *    实测出的盒子——增长与收缩同样适用。
 * 2. 网格容器上的 ResizeObserver 汇报列宽变化；条目
 *    盒子跟随其内容，因此内容增长也会逐卡片触发。两者
 *    都汇入响应式的 `tick`，由它重新执行测量 effect。
 * 3. 每个 `[data-masonry-item]` 包装器都是 `display: contents`，因此内部
 *    的卡片才是真正的网格项；行跨度设在该卡片上，
 *    卡片自身的 class/style 从不被改动。
 */
import { createSubscriber } from 'svelte/reactivity'
import { SvelteMap } from 'svelte/reactivity'
import { ITEM_ATTRIBUTE, ROW_UNIT } from './constants.js'

export function attachMasonry() {
	let container: HTMLElement | null = null
	let rowGapPx = 0
	/** 包装器元素 -> 它所观察的卡片元素 */
	const observedInners = new SvelteMap<HTMLElement, HTMLElement>()
	let itemObserver: ResizeObserver | null = null
	/** 待执行的稳定遍帧：在跨度停止变化前反复重新测量。 */
	let settleFrame: number | null = null

	function readGap(): number {
		if (!container) return 0
		const styles = getComputedStyle(container)
		return parseFloat(styles.rowGap) || parseFloat(styles.columnGap) || 0
	}

	/**
	 * 测量一个条目并在卡片元素上应用其行跨度。当
	 * 跨度发生变化时返回 true，即布局需要再跑一遍稳定遍。
	 */
	function measureItem(wrapper: HTMLElement): boolean {
		// display: contents 会完全移除包装器的盒子，因此卡片
		// （第一个元素子节点）才是真正的网格项。配合 `align-items:
		// start`，其边框盒等于内容的自然高度，因此
		// 盒子测量是精确的，内容收缩也能被跟踪。
		const inner = wrapper.firstElementChild as HTMLElement | null
		if (!inner) return false
		const height = inner.getBoundingClientRect().height
		// N 个单位行覆盖 N*ROW_UNIT + (N-1)*rowGap 的垂直空间；取能
		// 容纳实测内容高度的最小 N。
		const rows = Math.max(1, Math.ceil((height + rowGapPx) / (ROW_UNIT + rowGapPx)))
		const applied = `span ${rows}`
		if (inner.style.gridRow === applied) return false
		inner.style.gridRow = applied
		return true
	}

	function measureAll(): boolean {
		if (!container) return false
		let changed = false
		for (const child of container.children) {
			if (child instanceof HTMLElement && child.hasAttribute(ITEM_ATTRIBUTE)) {
				changed = measureItem(child) || changed
			}
		}
		return changed
	}

	function scan(): void {
		if (!container || !itemObserver) return
		for (const child of container.children) {
			if (!(child instanceof HTMLElement) || !child.hasAttribute(ITEM_ATTRIBUTE)) continue
			const inner = child.firstElementChild
			if (inner instanceof HTMLElement) {
				// 卡片根节点被替换（条目被重新创建）时重新观察。
				const prev = observedInners.get(child)
				if (prev !== inner) {
					if (prev) itemObserver.unobserve(prev)
					itemObserver.observe(inner)
					observedInners.set(child, inner)
				}
			}
			measureItem(child)
		}
		// 移除已消失条目的观察器。
		for (const [wrapper, inner] of observedInners) {
			if (!container.contains(wrapper)) {
				itemObserver.unobserve(inner)
				observedInners.delete(wrapper)
			}
		}
	}

	const setup = createSubscriber((update) => {
		if (!container) return undefined

		// 容器尺寸变化覆盖列宽变化；卡片盒子跟随其
		// 内容（align-items: start），因此内容变化逐卡片触发。
		itemObserver = new ResizeObserver(() => update())
		itemObserver.observe(container)

		const mutation = new MutationObserver(scan)
		mutation.observe(container, { childList: true })

		rowGapPx = readGap()
		measureAll()
		scan()

		return () => {
			mutation.disconnect()
			itemObserver?.disconnect()
			itemObserver = null
			observedInners.clear()
		}
	})

	return {
		/** attachment：注册容器，返回清理函数。 */
		attach(element: HTMLElement) {
			container = element

			return () => {
				if (settleFrame !== null) {
					cancelAnimationFrame(settleFrame)
					settleFrame = null
				}
				itemObserver?.disconnect()
				itemObserver = null
				observedInners.clear()
				container = null
			}
		},
		/** 响应式 tick：在模板 effect 中读取它即可触发重新测量。 */
		get tick() {
			return setup()
		},
		/** 重新测量所有条目；连续两遍结果一致才停止循环。 */
		measure() {
			rowGapPx = readGap()
			if (!container) return
			if (settleFrame !== null) {
				cancelAnimationFrame(settleFrame)
				settleFrame = null
			}
			if (!measureAll()) return
			// 应用新跨度会重新布局网格；只要跨度还在变化就继续测量
			// （有上界——滞后的内容变化在字体/图片稳定后也会通过
			// ResizeObserver 送达）。
			let passes = 1
			const settle = () => {
				passes++
				if (container && measureAll() && passes < 6) {
					settleFrame = requestAnimationFrame(settle)
				} else {
					settleFrame = null
				}
			}
			settleFrame = requestAnimationFrame(settle)
		},
	}
}
