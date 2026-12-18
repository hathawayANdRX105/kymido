<script lang="ts">
	// IconRail —— 领域级活动栏：最左侧的窄固定列，每个产品领域一个图标，
	// 退出登录固定在底部。
	// 点击某个领域会切换侧边栏的分组，并跳转到该
	// 领域的默认页面。
	//
	// 自定义组件形态（“组合”）：图标来自 `$kit/icon` 名称
	// 注册表（外壳中绝不直接导入 lucide），颜色与
	// 激活态都读取主题令牌。
	import { CatIcon, CatThemeIcon } from '$ui/icon/cat/index.js'
	import { DomainIcon } from '$ui/icon/index.js'
	import { IconButton } from '$kit/icon-button/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { cn } from '$helper/utils.js'
	import type { NavDomain } from '$router/nav.js'
	import { themeState, toggleTheme } from '$theme/index.svelte.js'
	import { LanguageToggle } from '$kit/language-toggle/index.js'

	let {
		domains,
		activeId,
		onSelect,
	}: {
		domains: NavDomain[]
		activeId: string
		onSelect: (id: string) => void
	} = $props()

</script>

<div class="icon-rail">
	<nav class="icon-rail-nav" aria-label={t('rail.aria')}>
		<div class="rail-slot rail-home">
			<IconButton
				size="sm"
				onclick={() => (window.location.hash = '#home')}
				aria-label="kymido"
				title="kymido"
				data-testid="icon-rail-home"
				class="rail-button size-9 text-foreground hover:bg-transparent hover:text-foreground"
			>
				<span class="rail-brand">
					<span class="rail-brand-label font-mono" aria-hidden="true">kymido</span>
					<CatIcon name="cat-logo" size={26} class="size-[26px]" hover={false} />
				</span>
			</IconButton>
		</div>
		{#each domains as domain (domain.id)}
			<div class="rail-slot">
				{#if domain.id === activeId}
					<span class="rail-marker" aria-hidden="true"></span>
				{/if}
				<IconButton
					size="sm"
					onclick={() => onSelect(domain.id)}
					aria-label={t(domain.labelKey)}
					aria-current={domain.id === activeId ? 'true' : undefined}
					title={t(domain.labelKey)}
					data-testid="icon-rail-item"
					data-domain={domain.id}
					class={cn(
						'rail-button size-9 text-muted-foreground',
						domain.id === activeId &&
							'bg-sidebar-accent text-sidebar-accent-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground',
					)}
				>
					<DomainIcon name={domain.icon} size={20} class="size-5" hover={false} />
				</IconButton>
			</div>
		{/each}
	</nav>
	<div class="icon-rail-account">
		<LanguageToggle class="size-9 text-muted-foreground" />
		<IconButton
			size="sm"
			onclick={toggleTheme}
			aria-label={t('sidebar.theme.toggle')}
			title={t('sidebar.theme.toggle')}
			data-testid="rail-theme"
			class="size-9 text-muted-foreground"
		>
			<CatThemeIcon name={themeState.current === 'dark' ? 'sun' : 'moon'} size={20} class="size-5" />
		</IconButton>
	</div>
</div>

<style>
	/* 图标栏与侧边栏共用一张卡片，接缝处有一条 1px 分隔线。 */
	.icon-rail {
		position: relative;
		z-index: 20;
		display: flex;
		flex: none;
		flex-direction: column;
		align-items: center;
		width: var(--rail-width, 3rem);
		padding-block: 0.75rem;
		border: 1px solid var(--border);
		border-radius: var(--panel-radius) 0 0 var(--panel-radius);
		background-color: var(--background);
		color: var(--muted-foreground);
	}

	.icon-rail-nav,
	.icon-rail-account {
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 0.5rem;
	}

	.icon-rail-account {
		margin-top: auto;
	}

	.rail-slot {
		position: relative;
		display: flex;
	}

	/* 图标按钮的内边距：36px 里给猫形留 4px 呼吸位。 */
	:global(.icon-rail .rail-button) {
		padding: 4px;
	}

	/* 首页品牌与领域之间留 16px（导航 8px + 这里 8px）。 */
	.rail-home {
		margin-bottom: 0.5rem;
	}

	/* 首页品牌：名称常驻在猫形上方，无底色。 */
	.rail-brand {
		display: flex;
		flex-direction: column;
		align-items: center;
		line-height: 0;
	}

	/* 品牌字：Geist Mono，自然字宽居中。 */
	.rail-brand-label {
		font-size: 10px;
		line-height: 10px;
	}

	/* 激活标记：与侧边栏激活行同一种视觉语言，但更细。 */
	.rail-marker {
		position: absolute;
		left: -0.5rem;
		top: 50%;
		transform: translateY(-50%);
		width: 2px;
		height: 1rem;
		border-radius: 1px;
		background-color: var(--sidebar-primary);
	}
</style>
