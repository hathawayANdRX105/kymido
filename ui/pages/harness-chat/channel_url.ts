// 渠道卡片显示的短地址：去掉协议、常见顶级域与版本路径段，只为展示。
// 内部的 base_url 始终原样保存，这里不改动任何配置。

const COMMON_TLDS = new Set(['com', 'net', 'org', 'io', 'ai', 'dev', 'app', 'cn', 'co', 'xyz'])
const VERSION_SEGMENT = /^v\d+(?:[a-z]+)?$/i

export function compactBaseUrl(raw: string): string {
	const trimmed = raw.trim()
	if (!trimmed) return ''
	const withoutScheme = trimmed.replace(/^[a-z][a-z0-9+.-]*:\/\//i, '')
	const slash = withoutScheme.indexOf('/')
	const authority = slash >= 0 ? withoutScheme.slice(0, slash) : withoutScheme
	const path = slash >= 0 ? withoutScheme.slice(slash) : ''

	const hostWithPort = authority.replace(/^www\./i, '')
	const portMatch = hostWithPort.match(/^(.*?)(:\d+)?$/)
	const hostname = portMatch?.[1] ?? hostWithPort
	const port = portMatch?.[2] ?? ''
	const labels = hostname.split('.')
	// IP 地址不剥顶级域；只有常见顶级域才去掉，其他域名原样保留。
	if (labels.length > 1 && !/^\d+$/.test(labels[0] ?? '')) {
		const last = labels[labels.length - 1] ?? ''
		if (COMMON_TLDS.has(last.toLowerCase())) labels.pop()
	}
	const compactHost = `${labels.join('.')}${port}`

	// 版本段（v1 / v2beta…）无论在路径哪一段都忽略，其余路径保留。
	const kept = path
		.split('/')
		.filter(Boolean)
		.filter((segment) => !VERSION_SEGMENT.test(segment))
	const tail = kept.length > 0 ? `/${kept.join('/')}` : ''
	return `${compactHost}${tail}`
}

/** 展示用省略：超过 max 个字（码点）就截断并补省略号。 */
export function truncateLabel(value: string, max = 10): string {
	const chars = Array.from(value)
	if (chars.length <= max) return value
	return `${chars.slice(0, max).join('')}…`
}
