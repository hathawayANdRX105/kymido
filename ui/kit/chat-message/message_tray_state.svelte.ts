// 移动端托盘开合：点消息面板展开/收起；桌面由 hover/focus 负责。
// 点按钮、链接或输入控件时不切换，避免复制动作把托盘又关掉。
export class MessageTrayState {
	open = $state(false)
	private readonly touch =
		typeof matchMedia !== 'undefined' && matchMedia('(hover: none)').matches

	toggle = (event: MouseEvent): void => {
		if (!this.touch) return
		const target = event.target
		if (target instanceof Element && target.closest('button, a, input, textarea, select')) return
		this.open = !this.open
	}
}
