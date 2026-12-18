// 请求头预设的文本解析：预设 headers 存的是 JSON 文本。
// 放在 helper 而不是 api，让 kit 与页面都能复用。
export function parsePresetHeaders(raw: string): Record<string, string> {
	if (!raw.trim()) return {}
	try {
		const parsed = JSON.parse(raw) as unknown
		if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {}
		const out: Record<string, string> = {}
		for (const [k, v] of Object.entries(parsed as Record<string, unknown>)) {
			if (typeof v === 'string' && k.trim()) out[k.trim()] = v
		}
		return out
	} catch {
		return {}
	}
}
