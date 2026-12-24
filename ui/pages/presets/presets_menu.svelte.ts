// 预设抽屉的共享开关：导航菜单等入口打开同一个 sheet。
// 预设是独立业务，与模型配置抽屉（model_combo）互不相干。

class PresetsMenuState {
	open = $state(false)

	show(): void {
		this.open = true
	}
}

export const presetsMenu = new PresetsMenuState()
