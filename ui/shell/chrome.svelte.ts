// Chrome：上下两块悬浮区域（顶栏、底部主导航 / 输入区）共用的可见性。
//
// 归属：外壳持有唯一结论，区域组件只消费，不各自判断滚动方向。
// 过去顶栏按“向上滚隐藏”、dock 按“向下滚隐藏”各自推导，两者永不同显同隐；
// 现在统一成一条：到顶、到底、不可滚动或正在向上滚时显示，向下滚时让位。
//
// 滚动意图不复制一份：直接复用主面板那一个实例，方向、保护带与锚点用的
// `atBottom` 因此永远同源。
//
// 桌面不做这套：窄屏才需要把纵向空间让给内容，宽屏顶栏与 dock 常驻。
import { createContext } from 'svelte'
import { type ScrollIntent, scrollPresence } from '$helper/scroll_intent.svelte.js'

/** 页面可登记“底部常显”的理由；新增理由时只在这里与调用处同步。 */
export type ChromeHoldReason = 'composer-focus' | 'composer-error' | 'composer-queue'

export class ChromeState {
	#intent: ScrollIntent
	/** 是否启用滚动让位；桌面恒为 false，可见性因此恒真。 */
	enabled = $state(false)
	/** 页面登记的“底部必须常显”理由（聚焦输入框、错误、排队消息…）。 */
	#holds = $state<ChromeHoldReason[]>([])
	/** 浮层整体可见性的补间：0 完全让位，1 完全就位。 */
	readonly presence = scrollPresence(() => this.visible)

	constructor(intent: ScrollIntent) {
		this.#intent = intent
	}

	/** 外壳主面板的滚动意图（与页面读到的是同一个实例）。 */
	get intent(): ScrollIntent {
		return this.#intent
	}

	/** 浮层整体可见性：滚动结论，或任一登记理由成立。 */
	get visible(): boolean {
		return !this.enabled || this.#intent.chromeVisible || this.#holds.length > 0
	}

	/** 回到底部锚点：只在离开底部时需要，与浮层是否让位无关（桌面同样需要）。 */
	get anchorVisible(): boolean {
		return !this.#intent.atBottom
	}

	/** 登记一条“底部常显”理由；同一理由重复登记只生效一次。 */
	hold(reason: ChromeHoldReason): void {
		if (this.#holds.includes(reason)) return
		this.#holds.push(reason)
	}

	/** 撤销登记；理由不存在时静默忽略（页面卸载可能晚于撤销）。 */
	release(reason: ChromeHoldReason): void {
		const index = this.#holds.indexOf(reason)
		if (index < 0) return
		this.#holds.splice(index, 1)
	}
}

export const [useChrome, provideChrome] = createContext<ChromeState>()
