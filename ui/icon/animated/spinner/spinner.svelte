<script lang="ts">
	// Spinner —— 统一的内联转圈。
	//
	// 动作按钮与 dock 菜单都需要「进行中」的转圈标记，若各自内联一份 SVG，
	// 同一动效就会散落成多份；这里集中一处，尺寸由调用方给。
	let { size = 14, class: className }: { size?: number; class?: string } = $props()
</script>

<svg
	class={className}
	width={size}
	height={size}
	viewBox="0 0 24 24"
	fill="none"
	stroke="currentColor"
	stroke-width="2"
	stroke-linecap="round"
	aria-hidden="true"
	data-spinner
>
	<path d="M21 12a9 9 0 1 1-6.219-8.56" />
</svg>