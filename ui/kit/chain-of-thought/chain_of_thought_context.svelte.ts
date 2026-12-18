// 思考链面板的展开状态：由根组件提供，标题/内容区消费。
import { getContext, setContext } from 'svelte'

const CHAIN_OF_THOUGHT_CONTEXT_KEY = 'chain-of-thought-context'

export class ChainOfThoughtContext {
	#isOpen = $state(false)
	#onOpenChange: ((open: boolean) => void) | undefined

	constructor(
		options: {
			isOpen?: boolean
			onOpenChange?: (open: boolean) => void
		} = {},
	) {
		this.#isOpen = options.isOpen ?? false
		this.#onOpenChange = options.onOpenChange
	}

	get isOpen() {
		return this.#isOpen
	}

	set isOpen(value: boolean) {
		this.#isOpen = value
		this.#onOpenChange?.(value)
	}
	setIsOpen = (open: boolean) => {
		this.isOpen = open
	}

	/** 外部受控值同步：不触发 onOpenChange，避免回环。 */
	sync(value: boolean) {
		this.#isOpen = value
	}

	toggle() {
		this.isOpen = !this.isOpen
	}
}

export function setChainOfThoughtContext(context: ChainOfThoughtContext) {
	setContext(CHAIN_OF_THOUGHT_CONTEXT_KEY, context)
}

export function getChainOfThoughtContext(): ChainOfThoughtContext {
	const context = getContext<ChainOfThoughtContext | undefined>(CHAIN_OF_THOUGHT_CONTEXT_KEY)
	if (!context) {
		throw new Error('ChainOfThought components must be used within ChainOfThought')
	}
	return context
}
