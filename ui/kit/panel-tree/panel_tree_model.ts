// PanelTree 的纯函数层：节点类型、路径拆链。

export type PanelTreeTone = 'danger' | 'warn' | 'ok'

export type PanelTreeNode = {
	/** 稳定 id；同时作为节点查找与链的键。 */
	id: string
	/** 显示文本（目录名 / 分类名）。 */
	label: string
	/** 状态点色调；非目录树（如问题树）用它区分严重程度。 */
	tone?: PanelTreeTone
	/** 已知子项；不传时由 loadChildren 懒加载。 */
	children?: PanelTreeNode[]
	/** 懒加载前是否还有子项；false 表示叶子。 */
	hasChildren?: boolean
}

export type PathSegment = { id: string; label: string }

/**
 * 把 root 之下的绝对路径拆成逐级节点（不含 root 本身）。
 * 目标就是 root 时返回空数组；不在 root 之下时返回 null。
 */
export function pathSegmentsUnder(rootId: string, target: string): PathSegment[] | null {
	const root = rootId.replace(/\/+$/, '')
	const clean = target.replace(/\/+$/, '')
	if (!root || !clean) return null
	if (clean === root) return []
	if (!clean.startsWith(`${root}/`)) return null
	const segments: PathSegment[] = []
	let acc = root
	for (const part of clean.slice(root.length + 1).split('/').filter(Boolean)) {
		acc += `/${part}`
		segments.push({ id: acc, label: part })
	}
	return segments
}

/** 由 root 与目标路径构造节点链（root 在前）；目标不在 root 之下时返回 null。 */
export function chainForPath(root: PanelTreeNode, target: string): PanelTreeNode[] | null {
	const segments = pathSegmentsUnder(root.id, target)
	if (!segments) return null
	return [root, ...segments.map((segment) => ({ id: segment.id, label: segment.label }))]
}
