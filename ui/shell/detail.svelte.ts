// Detail：shell 的右侧面板槽位。
//
// 用词约定（代码与沟通都沿用）：
// - pane：与 main pane 并列、不遮挡它的常驻面板；只用于左（nav）与右（detail）。
// - sheet：会盖住 main pane 的临时浮层。`kit/sheet` 才是浮层原语。
// 所以这里是 pane，不是 "sheet"。
//
// 归属：view（标题/副标题/正文/动作）由页面提供，shell 只负责摆位置。
// `content` 是页面自己模板里的 snippet，响应式因此仍留在产出记录的页面里。
//
// view 是"保持"的：关闭只收起面板，最后一条记录仍在，移动端左滑手势可以把
// 同一条记录拉回来。路由变化会清空它——所属页面（也就是 snippet 的 owner）
// 即将销毁。
import { createContext } from 'svelte'
import type { Snippet } from 'svelte'
import type { PageAction } from './page_actions.svelte.js'
import { ScrollIntent } from '$helper/scroll_intent.svelte.js'

export type DetailView = {
	/** 记录标识。同 id 重开时保留面板滚动位置。 */
	id: string
	/** 已本地化的标题。 */
	title: string
	/** 可选第二行：类型、密钥、状态等。 */
	subtitle?: string
	/** 自定义记录头；关闭与记录级动作仍由外壳提供。 */
	header?: Snippet<[]>
	/** 整页详情用明确的返回列表文案，省略时保留关闭图标。 */
	closeLabel?: string
	/** 正文，由所属页面渲染。 */
	content: Snippet<[]>
	/** 记录级动作（编辑、删除等），显示在面板头部。 */
	actions?: PageAction[]
	sectionNavigation?: boolean
	/**
	 * 面板提供"一键复制"的文本。全站已禁用文字选中（移动端选区手柄会跨面板乱飘），
	 * 因此复制一律走显式控件。
	 */
	copyText?: string
	/** 表单分区（FormPanel）需要贴边对齐时去掉正文内边距。 */
	flushBody?: boolean
}

export class DetailState {
	view = $state<DetailView | null>(null)
	open = $state(false)
	viewport: HTMLElement | null = $state(null)
	readonly intent = new ScrollIntent()

	readonly attachViewport = (element: HTMLElement) => {
		this.viewport = element
		this.intent.reset(element.scrollTop)
		const measure = () => {
			const top = element.scrollTop
			const max = element.scrollHeight - element.clientHeight
			this.intent.update(top, max)
		}
		element.addEventListener('scroll', measure, { passive: true })
		return () => {
			element.removeEventListener('scroll', measure)
			if (this.viewport === element) this.viewport = null
		}
	}

	/** 显示一条记录并打开面板。 */
	show(view: DetailView): void {
		this.view = view
		this.open = true
	}

	/** 不带记录地打开面板：首次进入时渲染空状态说明。 */
	openPane(): void {
		this.open = true
	}

	/** 关闭面板；view 保留，之后还能拉回来。 */
	close(): void {
		this.open = false
	}

	/** 丢弃保留的 view（路由变化 / 卸载）。 */
	clear(): void {
		this.view = null
		this.open = false
	}
}

/** shell 在两套布局之上提供该状态，页面消费它。 */
export const [useDetail, provideDetail] = createContext<DetailState>()
