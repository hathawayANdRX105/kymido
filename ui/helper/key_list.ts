// 密钥列表的纯逻辑：切分、去重合并、单条增删、掩码与「集合是否变化」。
// 放在 helper 层：连接字段（kit）与渠道弹窗（页面）共用同一套规则，
// 顺带消掉三处重复的 splitKeys 实现。

/** 换行文本 → 去重后的密钥列表（每行一个完整密钥，行内空白保留）。 */
export function splitKeys(value: string): string[] {
	return [...new Set(value.split('\n').map((entry) => entry.trim()).filter(Boolean))]
}

/** 展示用掩码：短密钥全星号，长密钥保留头 6 尾 4。 */
export function maskKey(key: string): string {
	if (key.length <= 10) return '*'.repeat(key.length)
	return `${key.slice(0, 6)}****${key.slice(-4)}`
}

/** 追加一个密钥（已存在则不重复）；返回新列表。 */
export function addKeyValue(list: readonly string[], key: string): string[] {
	const trimmed = key.trim()
	if (!trimmed) return [...list]
	return list.includes(trimmed) ? [...list] : [...list, trimmed]
}

/** 删除一个密钥；返回新列表。 */
export function removeKeyValue(list: readonly string[], key: string): string[] {
	return list.filter((entry) => entry !== key)
}

/** 两组密钥是否同集合（与顺序无关，去重后比较）。 */
export function sameKeySet(a: readonly string[], b: readonly string[]): boolean {
	const left = new Set(splitKeys(a.join('\n')))
	const right = new Set(splitKeys(b.join('\n')))
	if (left.size !== right.size) return false
	for (const key of left) if (!right.has(key)) return false
	return true
}
