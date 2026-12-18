<script lang="ts">
	// 思考程度滑轨：把模型支持的 effort 档位映射成 kit SliderEditor 的整数下标。
	// 拖动只更新本地预览（档位名实时跟随），松手/键盘操作由 onCommit 提交。
	import { SliderEditor } from '$kit/form/index.js'
	import { t } from '$i18n/index.svelte.js'
	import MotionSwap from '$shell/motion_swap.svelte'
	import type { ThinkingLevel } from '$api'

	let {
		levels,
		value,
		onchange,
		onpreview,
	}: {
		levels: ThinkingLevel[]
		value: ThinkingLevel
		onchange: (level: ThinkingLevel) => void
		/** 拖动中的实时档位；用于让外部按钮同步显示。 */
		onpreview?: (level: ThinkingLevel) => void
	} = $props()

	let index = $state(0)

	// 外部值变化（提交成功或回滚）时同步滑轨；拖动期间 value 不变，不会打断预览。
	$effect(() => {
		index = Math.max(0, levels.indexOf(value))
	})

	const shown = $derived(levels[index] ?? value)
	const lastIndex = $derived(Math.max(0, levels.length - 1))

	function labelAt(next: number): string {
		return levels[Math.round(next)] ?? value
	}
</script>

<div class="flex w-full min-w-0 flex-col gap-1.5">
	<div class="grid grid-cols-[1fr_auto_1fr] items-baseline text-[0.62rem] text-muted-foreground">
		<span>{t('harness.models.effort.faster')}</span>
		<MotionSwap as="span" token={shown} preset="blur" duration={180} class="px-2 text-center text-[0.75rem] font-medium text-foreground">{shown}</MotionSwap>
		<span class="text-right">{t('harness.models.effort.smarter')}</span>
	</div>
	<SliderEditor
		id="effort-slider"
		label={t('harness.models.effort.title')}
		hideLabel
		hideValue
		value={index}
		min={0}
		max={lastIndex}
		sliderMax={lastIndex}
		step={1}
		tickCount={levels.length}
		formatValue={labelAt}
		onValueChange={(next) => {
			index = Math.round(next)
			onpreview?.(levels[index] ?? value)
		}}
		onCommit={(next) => {
			const level = levels[Math.round(next)]
			if (level) onchange(level)
		}}
	/>
</div>
