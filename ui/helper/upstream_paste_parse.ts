// 上游配置粘贴解析 —— 从一段粘贴文本里拆出 Base URL 与密钥。
// 与 view_model 分开：这里只放解析算法与正则词表，view_model 继续只放视图行投影。
//
// 分词原理（划分点切分，先硬编码一批高置信开头）：
// - URL 头：http(s)://；密钥前缀：常见厂商 API key 前缀（参考 apikeys.guide），
//   如 OpenAI sk-/sk_、Stripe sk-/pk-/rk_、GitHub ghp_/ghs_/ghu_、Slack xox*、
//   AWS AKIA/ASIA、Google AIza、GitLab glpat-、HuggingFace hf_、Shopify shpat_。
// - 每个划分点起一个 chunk，到下一个划分点为止；无分隔长串因此也能切开。
// - URL chunk 按空白截断；key chunk 允许内部空格（行内密钥原样保留）。
// - 去中文是默认规则：chunk 尾部的中文与全角标点在校验前统一清掉。
// - URL 取最后一次出现（粘贴串里多个 URL 时以最后一个为准）；密钥保留全部、去重。

/** 粘贴解析结果：上游地址与密钥列表。 */
export interface ParsedUpstream {
	url: string
	keys: string[]
}

// 划分点：URL 头 + 常见 API 密钥前缀。后续可扩展为可配置词表。
const STARTER_PATTERN =
	/https?:\/\/|sk-|sk_|pk-|rk-|rk_|ghp_|ghs_|ghu_|gho_|ghr_|github_pat_|xox[baprse]-|AKIA|ASIA|AIza|glpat-|glptt-|glrt-|hf_|shpat_|shpss_|shpca_|dop_|npm_|dck_| sap_/gi
// 切出的 chunk 里，URL/密钥之后可能紧跟标点（逗号、引号、中文冒号等）。
const TRAILING_JUNK = /[\s,;:'"`).，。；：、）】》]+$/
// 密钥形态校验：英文/数字/`-`/`_` 连续段（行内密钥可含空格），最短 8 位。
const KEY_SHAPE = /^[A-Za-z0-9][A-Za-z0-9 _-]{7,}$/
// key chunk 允许内部空格（行内密钥原样保留），首尾必须落在密钥字符上。
const KEY_CHUNK_PATTERN = /^[A-Za-z0-9](?:[A-Za-z0-9 _-]*[A-Za-z0-9_-])?/
// 中文与全角标点区间，用于「去中文」。
const CJK_PATTERN = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3000-\u303f\uff00-\uffef]/g

/** 去掉文本中的中文与全角标点，保留 ASCII 部分。 */
export function stripChinese(text: string): string {
	return text.replace(CJK_PATTERN, '')
}

/** 从粘贴文本解析上游 URL 与密钥：按 URL 头与已知密钥前缀切分，兼容无分隔长串。 */
export function parseUpstreamText(text: string): ParsedUpstream {
	const starters = [...text.matchAll(STARTER_PATTERN)]
	if (starters.length === 0) return { url: '', keys: [] }

	const urls: string[] = []
	const keys: string[] = []
	starters.forEach((match, index) => {
		const start = match.index ?? 0
		const end =
			index + 1 < starters.length ? (starters[index + 1]!.index ?? text.length) : text.length
		const raw = text.slice(start, end)
		const is_url = /^https?:\/\//i.test(raw)
		const chunk = stripChinese(
			is_url ? (raw.match(/^\S+/) ?? [''])[0]! : (raw.match(KEY_CHUNK_PATTERN) ?? [''])[0]!,
		)
			.replace(TRAILING_JUNK, '')
			.trim()
		if (!chunk) return
		if (/^https?:\/\//i.test(chunk)) {
			if (!urls.includes(chunk)) urls.push(chunk)
			return
		}
		if (KEY_SHAPE.test(chunk) && !keys.includes(chunk)) keys.push(chunk)
	})
	return { url: urls[urls.length - 1] ?? '', keys }
}