// theme — 主题状态（移植自 ui/kit/src/appearance/theme.rs，仅 shell 子集）。
//
// Rust 三件套：预设通过 <html> 上的 `[data-theme]` 生效（只写
// data-theme，绝不加 .dark class — 那会激活 Tailwind 的 dark:
// 变体，并让预设深色与默认深色脱钩）；用户覆盖存放在
// localStorage 的 `ui-kit-theme`；切换在此处两个预设之间翻转。
//
// 状态存放在类实例中（svelte 规则：模块不得导出被重新赋值的
// $state — 改为持有者的属性上做变更）。

const STORAGE_KEY = 'ui-kit-theme'

export type ThemePreset = 'dark' | 'light'

class ThemeState {
	current = $state<ThemePreset>('dark')
}

export const themeState = new ThemeState()

export function initTheme(): void {
	const stored = localStorage.getItem(STORAGE_KEY)
	if (stored === 'dark' || stored === 'light') {
		themeState.current = stored
	}
	applyTheme()
}

export function toggleTheme(): void {
	themeState.current = themeState.current === 'dark' ? 'light' : 'dark'
	localStorage.setItem(STORAGE_KEY, themeState.current)
	applyTheme()
}

function applyTheme(): void {
	const html = document.documentElement
	if (themeState.current === 'dark') {
		html.removeAttribute('data-theme')
	} else {
		html.setAttribute('data-theme', 'light')
	}
	html.style.colorScheme = themeState.current
}
