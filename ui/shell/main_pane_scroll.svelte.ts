import { createContext, untrack } from 'svelte'
import { ScrollIntent } from '$helper/scroll_intent.svelte.js'

/** 外壳主面板提供唯一滚动根，页面内部组件通过上下文读取它。 */
export class MainPaneScrollState {
	viewport: HTMLElement | null = $state(null)
	readonly intent = new ScrollIntent()

	readonly attachViewport = (element: HTMLElement) => {
		this.viewport = element
		this.intent.reset(element.scrollTop)
		const measure = () => {
			const { scrollTop, scrollHeight, clientHeight } = element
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
