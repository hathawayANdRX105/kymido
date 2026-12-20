// 导航抽屉的共享开关：输入框上方的入口与 dock 的“更多”都打开同一个 sheet。

class NavMenuState {
	open = $state(false)

	show(): void {
		this.open = true
	}
}

export const navMenu = new NavMenuState()
