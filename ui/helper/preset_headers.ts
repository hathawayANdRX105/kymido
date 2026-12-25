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

/** 预设 headers JSON → 表格行（替换语义：选中预设后 rows 换成它；{} → 空行 = 清空自定义头）。 */
export function presetHeaderRows(raw: string): { name: string; value: string }[] {
	return Object.entries(parsePresetHeaders(raw)).map(([name, value]) => ({ name, value }))
}

/** 当前行与哪个预设一致（头名字大小写不敏感）；无匹配返回 null。 */
export function matchHeaderPreset(
	presets: readonly { key: string; headers: string }[],
	rows: readonly { name: string; value: string }[],
): string | null {
	const current = new Map(
		rows
			.filter((row) => row.name.trim())
			.map((row) => [row.name.trim().toLowerCase(), row.value.trim()] as const),
	)
	for (const preset of presets) {
		const entries = Object.entries(parsePresetHeaders(preset.headers))
		if (entries.length !== current.size) continue
		const same = entries.every(
			([name, value]) => current.get(name.trim().toLowerCase()) === value.trim(),
		)
		if (same) return preset.key
	}
	return null
}
