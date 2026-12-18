<script lang="ts">
	// LogoNone —— 「不设置图标」的占位标记。
	//
	// 不用任何图标库的字形：一个虚线方框加一道对角线，语义是"空/无"，
	// 尺寸与颜色语义跟品牌标记一致（currentColor、正方形），
	// 因此图标选择器与渠道列表里可以直接当默认项渲染。
	let { size = 16, class: className }: { size?: number; class?: string } = $props()
</script>

<svg
	xmlns="http://www.w3.org/2000/svg"
	width={size}
	height={size}
	viewBox="0 0 24 24"
	fill="none"
	stroke="currentColor"
	stroke-width="1.75"
	stroke-linecap="round"
	stroke-linejoin="round"
	class={className}
	aria-hidden="true"
	focusable="false"
>
	<rect x="3" y="3" width="18" height="18" rx="4" stroke-dasharray="4 3" />
	<path d="M8 8l8 8" stroke-dasharray="3 2" />
</svg>
