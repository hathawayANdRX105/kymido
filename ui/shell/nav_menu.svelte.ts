// 导航抽屉的共享开关：页头右侧按钮与 dock 的“更多”都打开同一个 sheet。

class NavMenuState {
	open = $state(false)

	show(): void {
		this.open = true
	}
}

export const navMenu = new NavMenuState()
