<script lang="ts">
	import Beam from './beam.svelte'
	import { themeState } from '$theme/index.svelte.js'
	import type { ComponentProps } from 'svelte'

	let { children, activateOnHover = false, ...rest }: ComponentProps<typeof Beam> = $props()
	const strokeOpacity = $derived(themeState.current === 'light' ? 4 : 2)
	const colorVariant = $derived(themeState.current === 'light' ? 'colorful' : 'mono')
	const staticColors = $derived(themeState.current === 'dark')
	// 柔化光段头尾，不改变边框遮罩形状。
	const beamCss = `
[data-beam="{id}"][data-active]::after,
[data-beam="{id}"][data-fading]::after {
  -webkit-mask:
    conic-gradient(
      from var(--beam-angle-{id}),
      transparent 0%, transparent 26%,
      rgba(255, 255, 255, 0.04) 33%,
      rgba(255, 255, 255, 0.16) 41%,
      rgba(255, 255, 255, 0.38) 48%,
      white 55%, white 77%,
      rgba(255, 255, 255, 0.38) 84%,
      rgba(255, 255, 255, 0.16) 91%,
      rgba(255, 255, 255, 0.04) 97%,
      transparent 100%
    ),
    linear-gradient(#fff 0 0) content-box,
    linear-gradient(#fff 0 0);
  -webkit-mask-composite: source-in, xor;
  mask:
    conic-gradient(
      from var(--beam-angle-{id}),
      transparent 0%, transparent 26%,
      rgba(255, 255, 255, 0.04) 33%,
      rgba(255, 255, 255, 0.16) 41%,
      rgba(255, 255, 255, 0.38) 48%,
      white 55%, white 77%,
      rgba(255, 255, 255, 0.38) 84%,
      rgba(255, 255, 255, 0.16) 91%,
      rgba(255, 255, 255, 0.04) 97%,
      transparent 100%
    ),
    linear-gradient(#fff 0 0) content-box,
    linear-gradient(#fff 0 0);
  mask-composite: intersect, exclude;
}
`
</script>

<Beam {...rest} {colorVariant} {staticColors} {activateOnHover} {strokeOpacity} borderRadius={6} css={beamCss}>
	{@render children?.()}
</Beam>
