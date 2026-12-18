<script lang="ts">
	// 语言切换按钮：中/en 文字戴猫耳，rail、dock 与主页头部共用同一形态。
	import { Button } from '$kit/button/index.js'
	import { CatEars } from '$ui/icon/cat/index.js'
	import { i18n, setLocale, t } from '$i18n/index.svelte.js'

	let { class: className }: { class?: string } = $props()
</script>

<Button
	variant="ghost"
	size="icon"
	class={className}
	onclick={() => setLocale(i18n.current === 'zh' ? 'en' : 'zh')}
	aria-label={t('home.nav.language')}
	title={t('home.nav.language')}
	data-testid="language-toggle"
>
	<span class="language-mark font-mono text-xs leading-none" aria-hidden="true">
		<span class="language-text">{i18n.current === 'zh' ? 'en' : '中'}</span>
		<span class="language-ears"><CatEars size={16} /></span>
	</span>
</Button>

<style>
	.language-mark {
		position: relative;
		display: grid;
		place-items: center;
	}

	/* 耳朵悬在字顶上方：中间凹口留 3px，外侧耳尖留 2px。 */
	.language-ears {
		position: absolute;
		left: 50%;
		top: -7px;
		transform: translateX(-50%);
	}
</style>
