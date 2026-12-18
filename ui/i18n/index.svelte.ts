// i18n —— 区域设置状态与键解析（shell 子集，移植自 ui/i18n）。
//
// Rust crate 会把 locales/{zh,en}.yaml 编译进二进制；这里同样的
// 表以 JSON 形式存放于本模块旁。键是扁平的点分字符串
// ("sidebar.search_placeholder")；回退为 zh，与 Rust 的
// `fallback = ["zh"]` 契约一致：英文表缺失的键会回退
// 到中文（这是待清理的债务，规则与 Rust 侧相同）。
//
// 状态保存在类实例中（svelte 规则：模块不得导出被重新赋值的
// $state —— 改为修改持有者的属性，模式与
// shadcn SidebarState 上下文相同）。
import zh from './locales/zh.json'
import en from './locales/en.json'

export type Locale = 'zh' | 'en'

const tables: Record<Locale, Record<string, string>> = {
	zh: flatten(zh),
	en: flatten(en),
}

const STORAGE_KEY = 'ferrite-locale'

class LocaleState {
	current = $state<Locale>('zh')
}

export const i18n = new LocaleState()

export function initLocale(): void {
	const stored = localStorage.getItem(STORAGE_KEY)
	if (stored === 'zh' || stored === 'en') {
		i18n.current = stored
	}
	document.documentElement.lang = i18n.current
}

export function setLocale(next: Locale): void {
	i18n.current = next
	localStorage.setItem(STORAGE_KEY, next)
	document.documentElement.lang = next
}

// 用扁平表解析单个点分键；缺失 → 键本身
// (与 rust-i18n 的回退行为一致，并让缺失键可见)。
export function t(key: string): string {
	const value = tables[i18n.current]?.[key]
	if (value !== undefined) return value
	const fallback = tables.zh[key]
	return fallback !== undefined ? fallback : key
}

/**
 * 解析一个键并替换 `{name}` 占位符。带数字的
 * 句子走这里而非字符串拼接，使词序保留在
 * 区域设置表中。
 */
export function formatKey(key: string, values: Record<string, string | number> = {}): string {
	return Object.entries(values).reduce(
		(text, [name, value]) => text.replaceAll(`{${name}}`, String(value)),
		t(key),
	)
}

function flatten(obj: Record<string, unknown>, prefix = ''): Record<string, string> {
	const out: Record<string, string> = {}
	for (const [k, v] of Object.entries(obj)) {
		const path = prefix ? `${prefix}.${k}` : k
		if (v !== null && typeof v === 'object') {
			Object.assign(out, flatten(v as Record<string, unknown>, path))
		} else {
			out[path] = String(v)
		}
	}
	return out
}
