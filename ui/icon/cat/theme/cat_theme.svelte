<script lang="ts">
	// 猫头主题切换图标：实心轮廓，太阳/月亮以遮罩镂空；颜色随 currentColor，
	// 因此浅色/深色主题共用一套文件。
	let { name, size = 20, class: className }: {
		name: 'sun' | 'moon'
		size?: number
		class?: string
	} = $props()

	// 同一页面可能同时存在多个实例，遮罩 id 必须唯一。
	const maskId = $props.id()
</script>

<svg
	xmlns="http://www.w3.org/2000/svg"
	width={size}
	height={size}
	viewBox="0 0 32 32"
	fill="none"
	class={className}
	aria-hidden="true"
	focusable="false"
	data-cat-theme={name}
>
	<defs>
		<!-- 遮罩里的黑白是亮度而不是主题色：白色保留、黑色镂空。 -->
		<mask id={maskId} maskUnits="userSpaceOnUse" x="0" y="0" width="32" height="32">
			<rect width="32" height="32" fill="#fff" />
			<g transform="translate(8.5 10.6) scale(0.625)">
				{#if name === 'sun'}
					<circle cx="12" cy="12" r="4" fill="#000" stroke="none" />
					<g fill="none" stroke="#000" stroke-width="2" stroke-linecap="round">
						<path d="M12 2v2" />
						<path d="M12 20v2" />
						<path d="m4.93 4.93 1.41 1.41" />
						<path d="m17.66 17.66 1.41 1.41" />
						<path d="M2 12h2" />
						<path d="M20 12h2" />
						<path d="m6.34 17.66-1.41 1.41" />
						<path d="m19.07 4.93-1.41 1.41" />
					</g>
				{:else}
					<path
						d="M12 1.992a10 10 0 1 0 9.236 13.838c.341 -.82 -.476 -1.644 -1.298 -1.31a6.5 6.5 0 0 1 -6.864 -10.787l.077 -.08c.551 -.63 .113 -1.653 -.758 -1.653h-.266l-.068 -.006l-.06 -.002z"
						fill="#000"
						stroke="none"
					/>
				{/if}
			</g>
		</mask>
	</defs>
	<path
		d="M3.7 16.4L3 4.8Q2.9 3 4.5 4L11 8Q16 6.6 21 8L27.5 4Q29.1 3 29 4.8L28.3 16.4C28.9 23.8 24.1 28.8 16 28.8 7.9 28.8 3.1 23.8 3.7 16.4Z"
		fill="currentColor"
		mask={`url(#${maskId})`}
	/>
</svg>
