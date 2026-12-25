// 渠道名自动推导：取 Base URL 的紧凑主机名（compactBaseUrl 去协议、常见 TLD、
// 版本段），例如 https://upstream-1.example.com/v1 → upstream-1.example。
// 与渠道卡片展示的短地址同一口径，用户一眼能对上。
import { compactBaseUrl } from '../harness-chat/channel_url.js'

const ASCII_ONLY = /^[\x20-\x7E]+$/

/** 从 Base URL 推导渠道名；URL 为空或主机名含非 ASCII 时返回 null。 */
export function deriveChannelName(baseUrl: string): string | null {
	const compact = compactBaseUrl(baseUrl)
	if (!compact) return null
	// 只取主机部分（compactBaseUrl 可能保留非版本路径段）。
	const host = compact.split('/')[0] ?? ''
	if (!host || !ASCII_ONLY.test(host)) return null
	return host
}

/**
 * 重名自增：base 已被占用时依次尝试 `base 2`、`base 3`…（大小写不敏感比较）。
 * existing 传入当前已有的渠道名列表。
 */
export function uniqueChannelName(base: string, existing: readonly string[]): string {
	const taken = new Set(existing.map((name) => name.trim().toLowerCase()))
	if (!taken.has(base.toLowerCase())) return base
	let index = 2
	while (taken.has(`${base} ${index}`.toLowerCase())) index += 1
	return `${base} ${index}`
}
