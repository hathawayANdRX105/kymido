<script lang="ts">
	// 点阵四态静态预览：12px（头部实际尺寸）与 48px（放大看对称性）。
	import { onMount } from 'svelte'
	import ThinkingMatrix from '$kit/dot-matrix/thinking_matrix.svelte'

	const phases = ['running', 'thinking', 'tool', 'blocked'] as const
	let checks = $state<string[]>([])

	/**
	 * 检查 48px 实例的左右/上下镜像对称性。
	 * 四态的 --dmx-delay/--dmx-peak 都是按角度旋转的动画编排（相位随角度旋转而不镜像相等），
	 * 不参与对称比较；静态属性（still 亮度、size 点径）必须镜像对称。
	 */
	function symmetryReport(phase: (typeof phases)[number]): string {
		const roots = [...document.querySelectorAll(`[data-matrix-phase="${phase}"]`)]
		const root = roots[roots.length - 1]
		if (!root) return `${phase}: missing`
		const dots = [...root.querySelectorAll('.dmx-dot')]
		const byPos = new Map<string, HTMLElement>()
		for (const dot of dots) {
			const el = dot as HTMLElement
			byPos.set(`${el.style.gridRow}:${el.style.gridColumn}`, el)
		}
		const prop = (el: HTMLElement, name: string) => el.style.getPropertyValue(name)
		const keys = ['--dmx-still', '--dmx-size']
		const mismatches: string[] = []
		for (const [pos, el] of byPos) {
			const [r, c] = pos.split(':').map(Number)
			const mirrors = [
				[`${r}:${8 - c}`, 'x'],
				[`${8 - r}:${c}`, 'y'],
			] as const
			for (const [mpos, axis] of mirrors) {
				const other = byPos.get(mpos)
				if (!other) {
					mismatches.push(`${axis}${pos}->${mpos} missing`)
					continue
				}
				for (const k of keys) {
					if (prop(el, k) !== prop(other, k)) {
						mismatches.push(`${axis}${pos}.${k}=${prop(el, k)} vs ${prop(other, k)}`)
					}
				}
			}
		}
		return mismatches.length === 0
			? `${phase}: symmetric (${dots.length} dots)`
			: `${phase}: asymmetric ${mismatches.slice(0, 4).join('; ')}`
	}

	onMount(() => {
		checks = phases.map(symmetryReport)
	})
</script>

<div class="min-h-screen space-y-6 bg-background p-4 text-foreground">
	{#each phases as phase (phase)}
		<div class="flex items-center gap-4">
			<span class="w-20 text-xs text-muted-foreground">{phase}</span>
			<ThinkingMatrix {phase} size={12} dotSize={1.3} speed={1.1} />
			<ThinkingMatrix {phase} size={24} dotSize={2.6} speed={1.1} />
			<ThinkingMatrix {phase} size={48} dotSize={5.2} speed={1.1} />
		</div>
	{/each}
	<pre class="text-[11px] leading-5">{checks.join('\n')}</pre>
</div>
