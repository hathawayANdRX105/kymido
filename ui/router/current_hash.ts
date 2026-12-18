// currentHash —— 读取 window hash（自 ui/shell/src/nav.rs 移植）。
//
/** 当前 URL hash（含 `#` 前缀；没有 hash 时为空
 * 字符串）。路由与宿主入口共用。 */
export function currentHash(): string {
	return window.location.hash
}

/** 主页公开展示；功能入口仍由会话边界保护。 */
export function isHomeHash(hash: string): boolean {
	return hash === '' || hash === '#' || hash === '#home'
}
