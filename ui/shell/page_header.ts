// 页面顶栏标题上下文 —— 外壳在顶栏左侧渲染当前页面的标题与副标题（如工作目录）。
// 页面挂载期间通过 `set` 写入，卸载或切走时写回 null，
// 避免其它域页面残留上一个页面的顶栏信息。
import { createContext } from 'svelte'
import { writable, type Writable } from 'svelte/store'
import type { Snippet } from 'svelte'

export type PageHeaderMeta = {
	title: string
	subtitle?: string | null
	subtitleTitle?: string | null
	/** 页面提供的顶栏左侧内容（如目录选择器），与标题同一行渲染。 */
	leading?: Snippet
	/** 页面提供的顶栏右侧内容（如上下文环），与导航按钮同一行渲染。 */
	trailing?: Snippet
}
export type PageHeaderStore = Writable<PageHeaderMeta | null>

export function createPageHeaderStore(): PageHeaderStore {
	return writable(null)
}

export const [usePageHeader, providePageHeader] = createContext<PageHeaderStore>()
