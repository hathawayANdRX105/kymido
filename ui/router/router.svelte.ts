// router —— hash 路由状态（移植自 ui/shell/src/shell.rs）。
//
// 路由状态只有一个 `activeHash`（归一化后的 hash：别名已展开，
// 空 hash 回落到首页）。当前域 / 分区 / 条目以及内容区都由它
// 经 resolveHash 推导，而不是各自保存一份。未知 hash 会置
// errorStatus = 'not_found'（错误页由入口渲染；外壳只负责布局）。
import { currentHash } from './current_hash.js'
import {
	domainDefaultHash,
	normalizeHash,
	resolveHash,
	type NavDomain,
	type ResolvedRoute,
} from './nav.js'
import type { ErrorStatus } from '../kit/error/status.js'

class RouterState {
	/** 原始请求的 hash，包含未知/受限的目标。 */
	requestedHash = $state('')
	activeHash = $state('')
	errorStatus = $state<ErrorStatus | null>(null)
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

	/** 把一个 hash 解析为路由状态；未知 hash 置 404 错误状态。 */
	private sync(hash: string): void {
		this.requestedHash = hash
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
