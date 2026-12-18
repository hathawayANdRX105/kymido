// 页面操作 —— 外壳为页面自有命令提供的菜单槽位。
//
// 移动端 dock 为当前活动页面渲染一个操作菜单。页面在挂载期间填充它
// （set），并在卸载时清空，因此菜单永远不会显示已不在屏幕上的
// 页面命令。
import { createContext } from 'svelte'

export type PageAction = {
	id: string
	/** 已本地化的标签；页面自行解析文案键。 */
	label: string
	/** kit 图标注册表中的名称。 */
	icon: string
	disabled?: boolean
	/// 进行中的动画：true 时菜单项图标替换为转圈（刷新这类异步命令用）。
	busy?: boolean
	onSelect: () => void
}

export class PageActionState {
	list = $state<PageAction[]>([])

	set(actions: PageAction[]): void {
		this.list = actions
	}

	clear(): void {
		this.list = []
	}
}

/** 外壳在任何页面挂载前就提供该 store；页面负责消费。 */
export const [usePageActions, providePageActions] =
	createContext<PageActionState>()
