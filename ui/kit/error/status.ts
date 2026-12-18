// error/status.ts — 错误页的状态词表，与 Rust 侧
// ui/kit/src/error/status.rs 中的定义保持一致。
//
// 只存在 401 / 403 / 404 / 500 / 503。由组合根（shell / 路由）
// 决定渲染哪一个；本模块只负责 code <-> 枚举 <-> i18n 键的映射。

export type ErrorStatus = 'unauthorized' | 'forbidden' | 'not_found' | 'internal_server_error' | 'under_maintenance'

export const ERROR_STATUS_CODE: Record<ErrorStatus, number> = {
	unauthorized: 401,
	forbidden: 403,
	not_found: 404,
	internal_server_error: 500,
	under_maintenance: 503,
}

/** i18n 键：`error.<status>.title` / `error.<status>.hint`；404 沿用
 * 历史命名 `not_found.*`（与 Rust 侧一致）。 */
export function errorTitleKey(status: ErrorStatus): string {
	return status === 'not_found' ? 'not_found.title' : `error.${status}.title`
}

export function errorHintKey(status: ErrorStatus): string {
	return status === 'not_found' ? 'not_found.hint' : `error.${status}.hint`
}

/** 默认 16:9 占位图，作为入口静态资源打包
 * （assets/placeholder.svg）。不使用 shadcn 的远程 URL：Tauri shell 的 CSP 是
 * `img-src 'self' data: blob:`，打包形态下远程图片会被拦截。 */
export const DEFAULT_ERROR_BACKGROUND = '/placeholder.svg'