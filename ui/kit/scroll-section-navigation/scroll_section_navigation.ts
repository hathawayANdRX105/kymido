export const SCROLL_SECTION_LIMIT = 6

export type ScrollSectionTarget = {
	element: HTMLElement
	id: string
	title: string
}

export function collectScrollSections(
	viewport: HTMLElement,
	selector: string,
): ScrollSectionTarget[] {
	return Array.from(viewport.querySelectorAll<HTMLElement>(selector))
		.filter((element) => !element.hidden && Boolean(element.id))
		.slice(0, SCROLL_SECTION_LIMIT)
		.map((element) => ({
			element,
			id: element.id,
			title:
				element.querySelector<HTMLElement>('[data-scroll-section-title]')?.textContent?.trim() ??
				'',
		}))
}

export function scrollSectionTop(
	viewport: HTMLElement,
	section: HTMLElement,
	offset: number,
): number {
	const top =
		section.getBoundingClientRect().top -
		viewport.getBoundingClientRect().top -
		viewport.clientTop +
		viewport.scrollTop -
		offset
	const maximum = Math.max(0, viewport.scrollHeight - viewport.clientHeight)
	return Math.min(Math.max(0, top), maximum)
}

export function activeScrollSection(
	viewport: HTMLElement,
	sections: readonly ScrollSectionTarget[],
	offset: number,
): string | null {
	if (sections.length === 0) return null
	const maximum = Math.max(0, viewport.scrollHeight - viewport.clientHeight)
	if (maximum > 2 && viewport.scrollTop >= maximum - 2) return sections.at(-1)!.id

	const readingLine = viewport.getBoundingClientRect().top + viewport.clientTop + offset + 2
	let active = sections[0]!.id
	for (const section of sections) {
		if (section.element.getBoundingClientRect().top > readingLine) break
		active = section.id
	}
	return active
}

export function resolveActiveScrollSection(
	sections: readonly ScrollSectionTarget[],
	selectedId: string | null,
	hoveredId: string | null,
	scrolledId: string | null,
): string | null {
	const sectionIds = new Set(sections.map(({ id }) => id))
	if (selectedId && sectionIds.has(selectedId)) return selectedId
	if (hoveredId && sectionIds.has(hoveredId)) return hoveredId
	if (scrolledId && sectionIds.has(scrolledId)) return scrolledId
	return sections[0]?.id ?? null
}
