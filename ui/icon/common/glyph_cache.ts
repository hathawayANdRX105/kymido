// 字形缓存：把 GLYPH_LOADERS 的一次性 import 收敛成进程内缓存。
//
// 同一个图标在页面上出现多次时只下载、只求值一次；
// 失败不缓存，下一次渲染还会重试。
// 键是动态图标名（运行时才知道），所以用 Map 而不是字面量 Record。
import type { Component } from 'svelte'
import { GLYPH_LOADERS } from './glyphs.js'

type GlyphComponent = Component<Record<string, unknown>>

const cache = new Map<string, GlyphComponent>()
const pending = new Map<string, Promise<GlyphComponent | null>>()

/** 取字形组件：未登记或加载失败时返回 null，由调用方回落静态渲染。 */
export function loadGlyph(name: string): Promise<GlyphComponent | null> {
	const ready = cache.get(name)
	if (ready) return Promise.resolve(ready)
	const inFlight = pending.get(name)
	if (inFlight) return inFlight

	const loader = GLYPH_LOADERS[name]
	if (!loader) return Promise.resolve(null)

	const task = loader().then(
		(module) => {
			cache.set(name, module.default)
			pending.delete(name)
			return module.default
		},
		() => {
			pending.delete(name)
			return null
		},
	)
	pending.set(name, task)
	return task
}

/** 仅用于测试与诊断：清空缓存，让下一次渲染重新走 import。 */
export function resetGlyphCache(): void {
	cache.clear()
	pending.clear()
}
