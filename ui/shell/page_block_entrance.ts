import { cubicOut } from 'svelte/easing'
import { tweened } from 'svelte/motion'

type BlockEntranceOptions = {
	stagger?: number
	duration?: number
	distance?: number
	reducedMotion?: boolean
}

type BlockStyle = {
	opacity: string
	transform: string
	filter: string
	transition: string
	willChange: string
}

const CARD_SELECTOR = '[data-slot="card"]'

function isVisibleBlock(element: HTMLElement): boolean {
	return element.getClientRects().length > 0 && element.getAttribute('aria-hidden') !== 'true'
}

/**
 * Cards are the leaf blocks. A top-level sibling without cards is also a block,
 * which covers headers, tables, forms, and custom panels without making their
 * layout wrapper a second animated block.
 */
export function selectPageBlocks(root: HTMLElement): HTMLElement[] {
	const selected = new Set<HTMLElement>()
	const pageRoots = Array.from(root.children).filter(
		(child): child is HTMLElement => child instanceof HTMLElement,
	)

	for (const pageRoot of pageRoots) {
		if (pageRoot.matches(CARD_SELECTOR)) {
			selected.add(pageRoot)
			continue
		}

		const children = Array.from(pageRoot.children).filter(
			(child): child is HTMLElement => child instanceof HTMLElement,
		)
		if (children.length === 0) {
			selected.add(pageRoot)
			continue
		}

		for (const child of children) {
			if (child.matches(CARD_SELECTOR) || !child.querySelector(CARD_SELECTOR)) {
				selected.add(child)
			}
		}
	}

	for (const card of root.querySelectorAll<HTMLElement>(CARD_SELECTOR)) selected.add(card)

	const order = new Map<HTMLElement, number>()
	root.querySelectorAll<HTMLElement>('*').forEach((element, index) => order.set(element, index))

	return Array.from(selected)
		.filter(isVisibleBlock)
		.sort((left, right) => (order.get(left) ?? 0) - (order.get(right) ?? 0))
}

export function animatePageBlocks(root: HTMLElement, options: BlockEntranceOptions = {}): () => void {
	const stagger = options.stagger ?? 70
	const duration = options.duration ?? 520
	const distance = options.distance ?? 24
	const reducedMotion =
		options.reducedMotion ?? window.matchMedia('(prefers-reduced-motion: reduce)').matches
	const blocks = selectPageBlocks(root)
	const cleanups: Array<() => void> = []

	if (reducedMotion || blocks.length === 0) return () => {}

	for (const [index, block] of blocks.entries()) {
		const original: BlockStyle = {
			opacity: block.style.opacity,
			transform: block.style.transform,
			filter: block.style.filter,
			transition: block.style.transition,
			willChange: block.style.willChange,
		}
		let current = 0
		let finished = false
		let timer = 0
		const motion = tweened(0, { duration, easing: cubicOut })

		const restore = () => {
			if (finished) return
			finished = true
			window.clearTimeout(timer)
			void motion.set(current, { duration: 0 })
			unsubscribe()
			block.style.opacity = original.opacity
			block.style.transform = original.transform
			block.style.filter = original.filter
			block.style.transition = original.transition
			block.style.willChange = original.willChange
		}
		const unsubscribe = motion.subscribe((value) => {
			current = value
			if (finished || !block.isConnected) return
			block.style.opacity = String(value)
			block.style.transform = `translate3d(0, ${(1 - value) * distance}px, 0) scale(${0.99 + value * 0.01})`
			block.style.transition = 'none'
			block.style.willChange = 'opacity, transform'
		})

		cleanups.push(restore)
		const delay = index * stagger
		void motion.set(1, { delay, duration })
		timer = window.setTimeout(restore, delay + duration + 60)
	}

	return () => {
		for (const cleanup of cleanups) cleanup()
	}
}
