import { describe, expect, it } from 'vitest'
import {
	activeScrollSection,
	collectScrollSections,
	resolveActiveScrollSection,
	scrollSectionTop,
	type ScrollSectionTarget,
} from './scroll_section_navigation.js'

function section(id: string, title: string, top: number): HTMLElement {
	return {
		id,
		hidden: false,
		querySelector: () => ({ textContent: title }),
		getBoundingClientRect: () => ({ top }),
	} as unknown as HTMLElement
}

function viewport(
	sections: HTMLElement[],
	state: { top?: number; scrollTop?: number; scrollHeight?: number; clientHeight?: number } = {},
): HTMLElement {
	return {
		querySelectorAll: () => sections,
		getBoundingClientRect: () => ({ top: state.top ?? 0 }),
		clientTop: 0,
		scrollTop: state.scrollTop ?? 0,
		scrollHeight: state.scrollHeight ?? 1000,
		clientHeight: state.clientHeight ?? 300,
	} as unknown as HTMLElement
}

describe('滚动分区导航', () => {
	it('按页面顺序收集分区，并限制为六个分区', () => {
		const elements = Array.from({ length: 8 }, (_, index) =>
			section(`section-${index}`, `标题${index}`, index * 100),
		)
		const targets = collectScrollSections(viewport(elements), '[data-scroll-section]')

		expect(targets.map(({ title }) => title)).toEqual([
			'标题0',
			'标题1',
			'标题2',
			'标题3',
			'标题4',
			'标题5',
		])
	})

	it('按阅读线选择当前分区，并在滚动到底部时选择最后一个', () => {
		const elements = [
			section('first', '第一个', 50),
			section('second', '第二个', 180),
			section('third', '第三个', 450),
		]
		const targets = elements.map((element) => ({
			element,
			id: element.id,
			title: '',
		})) satisfies ScrollSectionTarget[]

		expect(activeScrollSection(viewport(elements, { top: 100 }), targets, 100)).toBe('second')
		expect(activeScrollSection(viewport(elements, { scrollTop: 700 }), targets, 100)).toBe('third')
	})

	it('计算跳转位置并限制在可滚动范围', () => {
		const element = section('middle', '中间', 300)
		const view = viewport([element], {
			top: 100,
			scrollTop: 50,
			scrollHeight: 800,
			clientHeight: 300,
		})

		expect(scrollSectionTop(view, element, 20)).toBe(230)
		expect(scrollSectionTop(view, section('end', '末尾', 2000), 0)).toBe(500)
	})

	it('点击选中的分区优先于滚动阅读线并保持高亮', () => {
		const elements = [section('first', '第一个', 50), section('second', '第二个', 180)]
		const targets = elements.map((element) => ({
			element,
			id: element.id,
			title: '',
		})) satisfies ScrollSectionTarget[]

		expect(resolveActiveScrollSection(targets, 'second', null, 'first')).toBe('second')
		expect(resolveActiveScrollSection(targets, null, null, 'first')).toBe('first')
		expect(resolveActiveScrollSection(targets, 'second', 'first', 'first')).toBe('second')
	})
})
