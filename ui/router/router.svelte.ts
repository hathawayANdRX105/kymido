// router —— hash 路由状态（移植自 ui/shell/src/shell.rs）。
//
// 路由状态只有一个 `activeHash`（归一化后的 hash：别名已展开，
// 空 hash 回落到首页）。当前域 / 分区 / 条目以及内容区都由它
// 经 resolveHash 推导，而不是各自保存一份。未知 hash 会置
// errorStatus = 'not_found'（错误页由入口渲染；外壳只负责
// 布局）。外壳切到 #auth/#signup/#login 时
// 控制台会卸载；监听器会忽略这些 hash。
// 路由状态因此只有一个来源，不会被多处各存一份。
import { currentHash } from './current_hash.js'
import {
	domainDefaultHash,
	normalizeHash,
	resolveHash,
	type NavDomain,
	type ResolvedRoute,
} from './nav.js'
import type { ErrorStatus } from '../kit/error/status.js'

/** 属于认证界面而非控制台的 hash。 */
const AUTH_HASH: Record<string, true> = {
	'#auth': true,
	'#signup': true,
	'#login': true,
}

class RouterState {
	/** 原始请求的 hash，包含认证与受限/未知的目标。 */
	requestedHash = $state('')
	activeHash = $state('')
	errorStatus = $state<ErrorStatus | null>(null)
	/** 认证界面（#auth/#signup/#login）：控制台卸载，入口
	 * 渲染认证页。 */
	isAuth = $state(false)
	domains: NavDomain[] = []

	get notFound(): boolean {
		return this.errorStatus === 'not_found'
	}

	/** 安装 hashchange 监听；由应用入口调用。返回供卸载路径
	 * 使用的清理函数（常驻监听器写入已释放的信号在 Rust 侧
	 * 曾是真实的崩溃）。 */
	start(domains: NavDomain[], beforeSync?: (hash: string) => void): () => void {
		this.domains = domains

		const sync = () => {
			beforeSync?.(currentHash())
			this.sync(currentHash())
		}
		sync()
		window.addEventListener('hashchange', sync)
		return () => window.removeEventListener('hashchange', sync)
	}

	/** 把一个 hash 解析为路由状态。认证 hash 会卸载控制台
	 * （activeHash = ''）；未知 hash 置 404 错误状态。 */
	private sync(hash: string): void {
		this.requestedHash = hash
		if (AUTH_HASH[hash]) {
			this.isAuth = true
			this.errorStatus = null
			this.activeHash = ''
			return
		}
		this.isAuth = false
		const route = normalizeHash(this.domains, hash)
		this.errorStatus = route === null ? 'not_found' : null
		if (route !== null) this.activeHash = route
	}

	/** 当前（域、分区、条目）；未解析时为 null。 */
	get activeRoute(): ResolvedRoute | null {
		return resolveHash(this.domains, this.activeHash)
	}

	/** 域的默认落地 hash（供首页链接使用）。 */
	get homeHash(): string {
		return `#${domainDefaultHash(this.domains, 0)}`
	}
}

export const router = new RouterState()
