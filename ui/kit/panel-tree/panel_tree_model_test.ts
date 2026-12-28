import { describe, expect, it } from 'vitest'
import { chainForPath, pathSegmentsUnder } from './panel_tree_model.js'

describe('PanelTree 路径拆分', () => {
	it('把 root 之下的路径拆成逐级节点', () => {
		expect(pathSegmentsUnder('/home/dev', '/home/dev/projects/ui')).toEqual([
			{ id: '/home/dev/projects', label: 'projects' },
			{ id: '/home/dev/projects/ui', label: 'ui' },
		])
	})

	it('目标就是 root 时返回空数组', () => {
		expect(pathSegmentsUnder('/home/dev', '/home/dev')).toEqual([])
		expect(pathSegmentsUnder('/home/dev/', '/home/dev')).toEqual([])
	})

	it('root 之外的路径返回 null', () => {
		expect(pathSegmentsUnder('/home/dev', '/tmp/x')).toBeNull()
		expect(pathSegmentsUnder('/home/dev', '/home/developer/x')).toBeNull()
		expect(pathSegmentsUnder('/home/dev', '')).toBeNull()
	})

	it('由 root 构造节点链，root 在首位', () => {
		const root = { id: '/home/dev', label: '/home/dev' }
		expect(chainForPath(root, '/home/dev/work')).toEqual([
			root,
			{ id: '/home/dev/work', label: 'work' },
		])
		expect(chainForPath(root, '/elsewhere')).toBeNull()
	})
})
