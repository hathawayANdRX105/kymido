// Request activity is independent of Svelte so navigation can await finite API work.
let requestSequence = 0
const activeSequences = new Set<number>()
const waiters = new Set<() => void>()

export function getApiRequestSequence(): number {
	return requestSequence
}

export function getActiveApiRequestCount(): number {
	return activeSequences.size
}

export function beginApiRequest(): number {
	const sequence = ++requestSequence
	activeSequences.add(sequence)
	notifyWaiters()
	return sequence
}

export function endApiRequest(sequence: number): void {
	if (activeSequences.delete(sequence)) notifyWaiters()
}

function notifyWaiters(): void {
	for (const notify of waiters) notify()
}

function hasActiveRequestAfter(afterSequence: number): boolean {
	for (const sequence of activeSequences) {
		if (sequence > afterSequence) return true
	}
	return false
}

/** Ignore pre-snapshot requests; resolve after later requests settle and stay quiet. */
export function waitForApiIdle(
	afterSequence: number,
	quietMs: number,
	signal?: AbortSignal,
): Promise<void> {
	return new Promise<void>((resolve, reject) => {
		let timer: ReturnType<typeof setTimeout> | undefined
		const cleanup = (): void => {
			clearTimeout(timer)
			waiters.delete(evaluate)
			signal?.removeEventListener('abort', onAbort)
		}
		const onAbort = (): void => {
			cleanup()
			reject(new DOMException('Navigation cancelled', 'AbortError'))
		}
		const evaluate = (): void => {
			clearTimeout(timer)
			if (hasActiveRequestAfter(afterSequence)) return
			timer = setTimeout(() => {
				cleanup()
				resolve()
			}, quietMs)
		}
		if (signal?.aborted) {
			onAbort()
			return
		}
		signal?.addEventListener('abort', onAbort, { once: true })
		waiters.add(evaluate)
		evaluate()
	})
}
