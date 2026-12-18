// dock 状态：dock 各部分共享的测量与焦点记录。
//
// dock 是一枚悬浮胶囊：surface 在悬停/聚焦项下方鼓起（bump），圆盘标记当前项。
// 两个标记都要按子项元素实测，所以 kit 需要一份登记表：子项注册自己的节点，
// 根节点负责测量。用 `SvelteMap` 让"成员关系"本身可响应——普通 Map 需要版本
// 计数器，而在注册 effect 里对 `$state` 计数器做自增会同时读写同一信号，
// 直接触发 Svelte 的更新深度保护。
import { createContext } from 'svelte'
import { SvelteMap } from 'svelte/reactivity'
import { localMarker, rootScale } from './dock_metrics.js'

export type DockMarker = { x: number; size: number }

export class DockState {
	/** 悬停/聚焦项的 key（bump），没有时回退到激活项。 */
	focusKey = $state<string | null>(null)
	root = $state<HTMLElement | null>(null)

	readonly items = new SvelteMap<string, HTMLElement>()
	/** 每个子项相对根节点的位置缓存，避免在派生里反复触发强制布局。 */
	readonly markers = new SvelteMap<string, DockMarker>()
	/** root font-size（px）：子项与轮廓都以 rem 为准，这里提供唯一的换算基准。
	 * 由 measureAll 一并刷新，字号设置变化会触发 resize → 重新测量。 */
	unitPx = 16

	register(key: string, element: HTMLElement): void {
		this.items.set(key, element)
	}

	unregister(key: string): void {
		this.items.delete(key)
	}

	focus(key: string): void {
		this.focusKey = key
	}

	blur(): void {
		this.focusKey = null
	}

	/** 统一测量一次全部子项，写入 markers 缓存。 */
	measureAll(): void {
		const root = this.root
		if (!root) return
		this.unitPx = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16
		const rootRect = root.getBoundingClientRect()
		// getBoundingClientRect 含祖先 transform/zoom 的缩放，left 却是局部坐标。
		// 用未变换的布局宽度求出缩放比，MotionSwap 入场（scale 0.98→1）期间
		// 测到的标记才不会永久偏小、越靠右偏差越大。
		const style = getComputedStyle(root)
		const scale = rootScale({
			rectWidth: rootRect.width,
			width: parseFloat(style.width),
			boxSizing: style.boxSizing,
			paddingLeft: parseFloat(style.paddingLeft) || 0,
			paddingRight: parseFloat(style.paddingRight) || 0,
			borderLeft: parseFloat(style.borderLeftWidth) || 0,
			borderRight: parseFloat(style.borderRightWidth) || 0,
		})
		this.markers.clear()
		for (const [key, element] of this.items) {
			const rect = element.getBoundingClientRect()
			this.markers.set(key, localMarker(rect, rootRect, scale))
		}
	}

	/** 读缓存：子项相对 dock 根节点的中心与宽度；未测量时为 null。 */
	marker(key: string | null): DockMarker | null {
		if (!key) return null
		return this.markers.get(key) ?? null
	}
}

/** dock 根节点提供状态，Item/Slot/Group 消费。 */
export const [useDock, provideDock] = createContext<DockState>()