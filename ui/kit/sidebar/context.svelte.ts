import { createContext } from "svelte";
import { IsMobile } from "./hooks/is_mobile.svelte.js";
import { SIDEBAR_KEYBOARD_SHORTCUT } from "./constants.js";

type Getter<T> = () => T;

export type SidebarStateProps = {
	/**
	 * 返回侧边栏当前开合状态的 getter 函数。
	 * 这里使用 getter 是为了支持 `Sidebar.Provider` 组件上的
	 * `bind:open`。
	 */
	open: Getter<boolean>;

	/**
	 * 设置侧边栏开合状态的函数。为了支持 `bind:open`，需要
	 * 一个修改开合状态的单一事实来源，确保状态能同步到
	 * 各子组件以及所有 `bind:` 引用。
	 */
	setOpen: (open: boolean) => void;
};

class SidebarState {
	readonly props: SidebarStateProps;
	open = $derived.by(() => this.props.open());
	openMobile = $state(false);
	setOpen: SidebarStateProps["setOpen"];
	#isMobile: IsMobile;
	state = $derived.by(() => (this.open ? "expanded" : "collapsed"));

	constructor(props: SidebarStateProps) {
		this.setOpen = props.setOpen;
		this.#isMobile = new IsMobile();
		this.props = props;
	}

	// 判断侧边栏是否处于移动端形态的便捷 getter；
	// 否则到处都得写 `sidebar.isMobile.current`
	get isMobile() {
		return this.#isMobile.current;
	}

	// 应用到 `<svelte:window>` 的事件处理器
	handleShortcutKeydown = (e: KeyboardEvent) => {
		if (e.key === SIDEBAR_KEYBOARD_SHORTCUT && (e.metaKey || e.ctrlKey)) {
			e.preventDefault();
			this.toggle();
		}
	};

	setOpenMobile = (value: boolean) => {
		this.openMobile = value;
	};

	toggle = () => {
		return this.#isMobile.current ? (this.openMobile = !this.openMobile) : this.setOpen(!this.open);
	};
}

const [getSidebarContext, setSidebarContext] = createContext<SidebarState>();

/**
 * 实例化一个新的 `SidebarState` 并放入上下文。
 *
 * @param props `SidebarState` 类的构造参数。
 * @returns  `SidebarState` 实例。
 */
export function setSidebar(props: SidebarStateProps): SidebarState {
	return setSidebarContext(new SidebarState(props));
}

/**
 * 从上下文中取出 `SidebarState` 实例。这是类实例，
 * 不能解构。
 * @returns `SidebarState` 实例。
 */
export function useSidebar(): SidebarState {
	return getSidebarContext()!;
}
