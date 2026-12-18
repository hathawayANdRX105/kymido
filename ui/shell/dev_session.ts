// 仅开发期的本地会话便利功能。
//
// 本地单用户模式没有登录/账号体系：后端用一个本地认证桩（任意 Bearer 都视为
// 本地 root）。这里只负责确保 API 客户端带上一个占位 Bearer，使 /api/harness/*
// 等受保护路由可用。生产环境不做事。
import { readAccessToken, storeSessionTokens } from '$api'

/** 占位访问令牌：本地认证桩只要求存在 Bearer 头。 */
export const LOCAL_DEV_TOKEN = 'local-dev'

/**
 * 确保开发会话可用：没有令牌时写入本地占位令牌。
 * 返回 true 表示应由本地开发档案兜底（本模式恒为 false：不需要后端登录）。
 */
export async function ensureDevSession(): Promise<boolean> {
	if (!import.meta.env.DEV) return false
	if (!readAccessToken()) storeSessionTokens(LOCAL_DEV_TOKEN, '', 'local')
	return false
}
