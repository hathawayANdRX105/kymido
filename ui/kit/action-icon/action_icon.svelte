<script lang="ts">
	// ActionIcon —— 动作按钮的三态外壳：idle → loading → success/error。
	//
	// 三个状态各给一个 snippet，组件只负责状态机与它们的切换：
	//   idle   —— 按需渲染，默认就是普通按钮内容
	//   loading —— 执行 `action()` 期间渲染，按钮禁用
	//   success —— action 成功后渲染，`holdMs` 后自回 idle
	//   error   —— action 抛错时渲染，`holdMs` 后自回 idle（可选，缺省等同于 idle）
	//
	// 它不决定长什么样：颜色、图标、文案全部由调用方在 snippet 里给，
	// 所以同一套状态机既能做「换整块内容的按钮」，也能做「只换图标」。
	import { onDestroy } from 'svelte'
	import type { Snippet } from 'svelte'
	import { cn } from '$helper/utils.js'
	import { buttonVariants, type ButtonSize, type ButtonVariant } from '$kit/button/index.js'

	type Phase = 'idle' | 'loading' | 'success' | 'error'

	let {
		action,
		class: className,
		disabled = false,
		loadingMs = 0,
		holdMs = 1400,
		errorHoldMs = 1800,
		onseffect,
		ariaLabel,
		successLabel,
		title,
		variant = 'ghost',
		size = 'default',
		idle,
		loading,
		success,
		error,
		children,
		...rest
	}: {
		/// 触发动作：返回值决定成功或失败，抛错即失败。
		action: () => Promise<void> | void
		class?: string
		/// 外部禁用（与 loading 期间的内建禁用叠加）。
		disabled?: boolean
		/// 加载态最短展示时长：动作本身几毫秒就完成时，也留出可感知的中间态。
		loadingMs?: number
		/// 成功态停留时长。
		holdMs?: number
		/// 失败态停留时长。
		errorHoldMs?: number
		/// 状态变化通知，便于调用方同步自己的状态（如整行变色）。
		onseffect?: (phase: Phase) => void
		/// 按钮的无障碍名称；`successLabel` 覆盖成功阶段的名称。
		ariaLabel?: string
		/// 成功阶段的无障碍名称，缺省与 `ariaLabel` 相同。
		successLabel?: string
		/// 悬停提示；缺省与 ariaLabel 一致。
		title?: string
		/// 按钮外观，直接沿用 kit Button 的变体表，避免各调用方手抄颜色类。
		variant?: ButtonVariant
		size?: ButtonSize
		idle: Snippet
		loading?: Snippet
		success?: Snippet
		error?: Snippet
		children?: Snippet
		/// 透传到 <button> 的其余属性（如 data-testid、aria-expanded）。
		[key: `data-${string}`]: string | undefined
	} = $props()

	let phase = $state<Phase>('idle')
	let timer: ReturnType<typeof setTimeout> | null = null

	const view = $derived(idle ?? children)

	function clearTimer(): void {
		if (timer !== null) clearTimeout(timer)
		timer = null
	}

	function settle(next: Phase, hold: number): void {
		clearTimer()
		phase = next
		onseffect?.(next)
		timer = setTimeout(() => {
			phase = 'idle'
			timer = null
			onseffect?.('idle')
		}, hold)
	}

	async function run(): Promise<void> {
		if (phase === 'loading' || disabled) return
		clearTimer()
		phase = 'loading'
		onseffect?.('loading')
		try {
			await Promise.all([
				action(),
				loadingMs > 0 ? new Promise<void>((r) => setTimeout(r, loadingMs)) : Promise.resolve(),
			])
		} catch {
			settle('error', errorHoldMs)
			return
		}
		settle('success', holdMs)
	}

	onDestroy(clearTimer)
</script>

<button
	type="button"
	class={cn(buttonVariants({ variant, size }), className)}
	disabled={disabled || phase === 'loading'}
	aria-label={phase === 'success' ? (successLabel ?? ariaLabel) : ariaLabel}
	title={title ?? ariaLabel}
	onclick={(event) => {
		event.stopPropagation()
		void run()
	}}
	{...rest}
>
	{#if phase === 'loading' && loading}
		{@render loading()}
	{:else if phase === 'success' && success}
		{@render success()}
	{:else if phase === 'error' && error}
		{@render error()}
	{:else if view}
		{@render view()}
	{/if}
</button>