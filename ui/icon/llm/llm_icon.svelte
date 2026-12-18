<script lang="ts">
	// LLM 图标：优先渲染具体模型标记，缺失时回退厂商标志；`none` 是占位。
	//
	// 模型标记是内联字符串（./models 的静态 ?raw 导入），同步渲染不会出现空白占位。
	// 标记保留自身颜色；单色标记由组件固定使用前景色，调用方不能通过父级 class 染色。
	import { cn } from '$helper/utils.js'
	import type { LlmIconName } from '../catalog.js'
	import { MODEL_MARKS, type ModelMarkName } from './models/index.js'
	import { VENDOR_MARKS, isMonoMark, type VendorName } from './brand_marks.js'
	import LogoNone from './logo_none.svelte'

	type Props = {
		name: LlmIconName
		size?: number
		class?: string
		'aria-hidden'?: boolean
		title?: string
	}

	let { name, size = 16, class: className, 'aria-hidden': ariaHidden, title }: Props = $props()

	const mark = $derived(
		MODEL_MARKS[name as ModelMarkName] ?? VENDOR_MARKS[name as VendorName] ?? null,
	)
	const mono = $derived(mark !== null && isMonoMark(mark))
</script>

<!-- `none` 是「不设置图标」的占位项，用自绘占位标记而不是任何模型标记。 -->
{#if name === 'none'}
	<span
		class={cn('inline-flex shrink-0 items-center justify-center', className)}
		aria-hidden={ariaHidden ?? true}
		{title}
	>
		<span class="text-muted-foreground"><LogoNone {size} /></span>
	</span>
{:else if mark}
	<span
		class={cn('inline-flex shrink-0 items-center justify-center', className)}
		aria-hidden={ariaHidden ?? true}
		{title}
		style="width:{size}px;height:{size}px"
	>
		<span
			class={cn(
				'block size-full text-foreground [&>svg]:size-full',
				mono && 'llm-mark-mono',
			)}
		>{@html mark}</span>
	</span>
{:else}
	<span
		class={cn('inline-block shrink-0', className)}
		aria-hidden={ariaHidden ?? true}
		style:width="{size}px"
		style:height="{size}px"
	></span>
{/if}

<style>
	:global(.llm-mark-mono svg),
	:global(.llm-mark-mono svg *) {
		fill: currentColor;
	}
</style>
