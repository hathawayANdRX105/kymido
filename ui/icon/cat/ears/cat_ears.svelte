<script lang="ts">
	// 猫耳线稿：只画一对耳朵，内部为空，可叠在文字或其它图形上。
	let { size = 16, class: className }: { size?: number; class?: string } = $props()
</script>

<svg
	xmlns="http://www.w3.org/2000/svg"
	width={size}
	height={size}
	viewBox="0 0 32 32"
	fill="none"
	stroke="currentColor"
	stroke-width="1.7"
	stroke-linecap="round"
	stroke-linejoin="round"
	class={className}
	aria-hidden="true"
	focusable="false"
	data-cat-ears
>
	<path
		d="M7.2 10.3C6.9 7.5 6.5 5.4 6.4 4.2 6.3 2.9 7.1 2.8 8 3.5L13.3 8Q16 6.9 18.7 8L24 3.5C24.9 2.8 25.7 2.9 25.6 4.2 25.5 5.4 25.1 7.5 24.8 10.3"
	/>
</svg>
