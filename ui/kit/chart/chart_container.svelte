<script lang="ts">
	import { cn, type WithElementRef } from "$helper/utils.js";
	import ChartStyle from "./chart_style.svelte";
	import { setChartContext, type ChartConfig } from "./chart_utils.js";
	import type { HTMLAttributes } from "svelte/elements";

	const uid = $props.id();

	let {
		ref = $bindable(null),
		id = uid,
		class: className,
		children,
		config,
		...restProps
	}: WithElementRef<HTMLAttributes<HTMLElement>> & {
		config: ChartConfig;
	} = $props();

	const chartId = $derived(`chart-${id || uid.replace(/:/g, "")}`);

	setChartContext({
		get config() {
			return config;
		},
	});
</script>

<div
	bind:this={ref}
	data-chart={chartId}
	data-slot="chart"
	class={cn(
		"flex aspect-video justify-center overflow-visible text-xs",
		// 覆盖
		//
		// 悬停时给点/标记加描边
		"[&_.lc-highlight-point]:stroke-transparent",
		// 覆盖折线默认描边颜色
		"[&_.lc-line]:stroke-border/50",

		// 保持 layerchart 的虚线悬停指示可见：它标出提示框与这些点所属的精确
		// x 位置，读数因此能与坐标轴相互印证（原生 shadcn 容器用 stroke-0
		// 把它隐藏了）。
		// 故意多套两层类：上面通用的 `[&_.lc-line]` 重新着色具有相同优先级，
		// 否则会按源码顺序取胜。
		"[&_.lc-line.lc-highlight-line]:stroke-foreground/30",

		// 默认情况下，在堆叠系列图上悬停某个点时，其他系列会降低不透明度，
		// 这里覆盖该行为。
		"[&_.lc-area-path]:opacity-100 [&_.lc-highlight-line]:opacity-100 [&_.lc-highlight-point]:opacity-100 [&_.lc-spline-path]:opacity-100 [&_.lc-text]:text-xs [&_.lc-text-svg]:overflow-visible",

		// 不想要坐标轴标签与图表之间的小刻度线，因此去掉其描边；另一种做法是
		// 在每张图的 x/y 轴上手动关闭 `tickMarks`，
		// 逐个图表设置。
		"[&_.lc-axis-tick]:stroke-0",

		// 不想要 x/y 轴上的标尺线：那里已经有网格线，标尺又渲染在标记之后，
		// 会与标记重叠，因此去掉。
		//
		"[&_.lc-rule-x-line:not(.lc-grid-x-rule)]:stroke-0 [&_.lc-rule-y-line:not(.lc-grid-y-rule)]:stroke-0",
		"[&_.lc-grid-x-radial-circle]:stroke-border [&_.lc-grid-x-radial-line]:stroke-border",
		"[&_.lc-grid-y-radial-circle]:stroke-border [&_.lc-grid-y-radial-line]:stroke-border",

		// 图例调整
		"[&_.lc-legend-swatch-button]:items-center [&_.lc-legend-swatch-button]:gap-1.5",
		"[&_.lc-legend-swatch-group]:items-center [&_.lc-legend-swatch-group]:gap-4",
		"[&_.lc-legend-swatch]:size-2.5 [&_.lc-legend-swatch]:rounded-[2px]",

		// 文本标签
		"[&_.lc-labels-text:not([fill])]:fill-foreground [&_text]:stroke-transparent",

		// x/y 轴刻度标签
		"[&_.lc-axis-tick-label]:fill-muted-foreground [&_.lc-axis-tick-label]:font-normal",
		"[&_.lc-tooltip-rects-g]:fill-transparent",
		"[&_.lc-layout-svg-g]:fill-transparent",
		"[&_.lc-root-container]:w-full",
		className
	)}
	{...restProps}
>
	<!-- 上面的 [&_.lc-*] 选择器深入 layerchart 的内部 DOM —— 原生的
	     shadcn 容器正是这样给图表套主题。这些选择器需随其编写的
	     layerchart 版本一起校验；这类选择器放在这里，
	     不要散落到各页面。 -->
	<ChartStyle id={chartId} {config} />
	{@render children?.()}
</div>
