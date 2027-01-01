import { createContext, untrack } from 'svelte'
import { EDGE_THRESHOLD, ScrollIntent } from '$helper/scroll_intent.svelte.js'

/** 外壳主面板提供唯一滚动根，页面内部组件通过上下文读取它。 */
export class MainPaneScrollState {
	viewport: HTMLElement | null = $state(null)
	scrollTop = $state(0)
	scrollHeight = $state(0)
	clientHeight = $state(0)
	readonly intent = new ScrollIntent()
	/** 距底部小于该阈值视为“贴底”，用于隐藏回到底部按钮。 */
	readonly atBottom = $derived(this.scrollHeight - this.scrollTop - this.clientHeight < EDGE_THRESHOLD)

	readonly attachViewport = (element: HTMLElement) => {
		this.viewport = element
		this.intent.reset(element.scrollTop)
		const measure = () => {
			const { scrollTop, scrollHeight, clientHeight } = element
			this.scrollTop = scrollTop
			this.scrollHeight = scrollHeight
			this.clientHeight = clientHeight
			this.intent.update(scrollTop, scrollHeight - clientHeight)
		}
		untrack(measure)
		element.addEventListener('scroll', measure, { passive: true })
		const observer = new ResizeObserver(measure)
		observer.observe(element)
		return () => {
			element.removeEventListener('scroll', measure)
			observer.disconnect()
			if (this.viewport === element) this.viewport = null
		}
	}

	scrollToBottom(): void {
		this.viewport?.scrollTo({ top: this.viewport.scrollHeight, behavior: 'smooth' })
	}
}

export const [useMainPaneScroll, provideMainPaneScroll] = createContext<MainPaneScrollState>()
