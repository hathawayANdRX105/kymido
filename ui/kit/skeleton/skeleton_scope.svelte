<script lang="ts" module>
	// SkeletonScope 的上下文契约：页面在根上声明一次 loading，
	// 子树里的结构组件（Card、Table、MetricCard、Chart……）自行决定骨架形态。
	// 用 getter 而不是布尔值传递，保持响应性。
	import { getContext, setContext } from 'svelte'

	const KEY = Symbol('kymido-skeleton-loading')

	export function setSkeletonLoading(source: () => boolean): void {
		setContext(KEY, source)
	}

	/** 组件内调用：返回响应式 loading getter（无 scope 时恒为 false）。 */
	export function getSkeletonLoading(): () => boolean {
		const source = getContext<(() => boolean) | undefined>(KEY)
		return source ?? (() => false)
	}
</script>

<script lang="ts">
	import type { Snippet } from 'svelte'

	let { loading = false, children }: { loading?: boolean; children?: Snippet } = $props()

	setSkeletonLoading(() => loading)
</script>

{@render children?.()}
