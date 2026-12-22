// 本地单用户模式的会话便利功能。
//
// 本地单用户模式没有登录/账号体系：后端用一个本地认证桩（任意 Bearer 都视为
// 本地 root）。这里负责确保 API 客户端带上一个占位 Bearer，使 /api/harness/*
// 等受保护路由可用——开发服务器（Vite）与由后端直接服务的静态构建都需要它，
// 否则所有 /api 请求都会因缺少 Bearer 而失败。
import { readAccessToken, storeSessionTokens } from '$api'

/** 占位访问令牌：本地认证桩只要求存在 Bearer 头。 */
export const LOCAL_DEV_TOKEN = 'local-dev'

/**
 * 确保本地会话可用：没有令牌时写入本地占位令牌。
 * 返回 true 表示应由本地开发档案兜底（本模式恒为 false：不需要后端登录）。
 */
export async function ensureDevSession(): Promise<boolean> {
	if (readAccessToken()) return false
	try {
		storeSessionTokens(LOCAL_DEV_TOKEN, '', 'local')
	} catch {
		// 无 localStorage（隐私模式等）时不阻塞启动。
	}
	return false
}
