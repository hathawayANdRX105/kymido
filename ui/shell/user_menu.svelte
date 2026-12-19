<script lang="ts">
	// UserMenu：侧栏底部的账户菜单。
	// 折叠态只占一行身份（头像首字母、名字、邮箱）；点击在同一张卡片内向上
	// 展开账户设置与退出登录，高度用 svelte/motion 的 Tween 过渡（与侧栏折叠
	// 同一套做法）。菜单只放账户级操作，外观（主题/语言）归 icon rail。
	import { Tween } from 'svelte/motion'
	import { cubicOut } from 'svelte/easing'
	import * as Collapsible from '$kit/collapsible/index.js'
	import { Button } from '$kit/button/index.js'
	import { CatIcon } from '$ui/icon/cat/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { cn } from '$helper/utils.js'
	import type { UserDto } from '$api'

	let {
		user,
		onAccount,
		onLogout,
		class: className,
	}: {
		user: UserDto | null
		onAccount?: () => void
		onLogout: () => void
		class?: string
	} = $props()

	let open = $state(false)
	// 面板内容按自身高度布局；外层容器动画到该高度，关闭时回到 0。
	let panelHeight = $state(0)
	const reveal = new Tween(0, { duration: 220, easing: cubicOut })
	$effect(() => {
		void reveal.set(open ? panelHeight : 0)
	})

	const name = $derived(user?.display_name?.trim() || user?.username || '')
	const email = $derived(user?.email ?? '')
	// 头像取名字前两个词的首字母；没有名字时退回邮箱。
	const initials = $derived(
		(name || email || '?')
			.split(/[\s@._-]+/)
			.filter(Boolean)
			.slice(0, 2)
			.map((part) => part[0]!.toUpperCase())
			.join(''),
	)
</script>

<!-- column-reverse：触发器在前、内容在后，视觉上内容从底部向上展开。 -->
<div class={cn('user-menu-card', className)}>
	<Collapsible.Root bind:open class="flex flex-col-reverse">
		<Collapsible.Trigger
			class="flex w-full items-center gap-2 px-2 py-1.5 text-left text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground focus-visible:bg-sidebar-accent focus-visible:text-sidebar-accent-foreground focus-visible:outline-none"
			aria-label={t('sidebar.account_menu')}
			data-testid="user-menu-trigger"
		>
			<span class="user-menu-avatar" aria-hidden="true">{initials}</span>
			<span class="user-menu-identity">
				<span class="user-menu-name">{name || email}</span>
				{#if email}
					<span class="user-menu-email">{email}</span>
				{/if}
			</span>
		</Collapsible.Trigger>
		<Collapsible.Content forceMount>
			<div
				class="user-menu-reveal"
				style:height={`${reveal.current}px`}
				inert={!open || undefined}
				aria-hidden={!open}
			>
				<div class="user-menu-actions" bind:clientHeight={panelHeight}>
					{#if onAccount}
						<Button
							variant="ghost"
							size="sm"
							class="w-full justify-start gap-2 font-normal"
							onclick={onAccount}
							data-testid="user-menu-account"
						>
							<CatIcon name="cat-settings" size={16} hover={false} />
							{t('relay.nav.group.settings')}
						</Button>
					{/if}
					<Button
						variant="ghost"
						size="sm"
						class="w-full justify-start gap-2 font-normal text-destructive hover:bg-destructive/10 hover:text-destructive"
						onclick={onLogout}
						data-testid="user-menu-logout"
					>
						<Icon name="log-out" size={16} />
						{t('sidebar.logout')}
					</Button>
				</div>
			</div>
		</Collapsible.Content>
	</Collapsible.Root>
</div>

<style>
	/* 整张卡片：身份行与展开区共用一条边框，展开区从卡片内部长出来。 */
	.user-menu-card {
		overflow: hidden;
		border: 1px solid var(--border);
		border-radius: calc(var(--radius) - 2px);
		background-color: var(--background);
	}
	/* 高度由 Tween 驱动；关闭时高度为 0，内容被裁掉但保留在 DOM 里供测量。 */
	.user-menu-reveal {
		overflow: hidden;
	}
	/* 展开区底色比身份行略亮一档，底边线与身份行分隔。 */
	.user-menu-actions {
		display: flex;
		flex-direction: column;
		gap: 0.125rem;
		padding: 0.25rem;
		border-bottom: 1px solid var(--border);
		background-color: color-mix(in srgb, var(--sidebar-accent) 50%, var(--background));
	}
	.user-menu-avatar {
		display: grid;
		place-items: center;
		flex: none;
		width: 1.75rem;
		height: 1.75rem;
		border-radius: 999px;
		background-color: var(--sidebar-accent);
		color: var(--sidebar-accent-foreground);
		font-size: var(--text-xs);
		font-weight: 600;
		text-transform: uppercase;
	}
	.user-menu-identity {
		display: flex;
		flex: 1;
		flex-direction: column;
		min-width: 0;
		line-height: 1.25;
	}
	.user-menu-name,
	.user-menu-email {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.user-menu-name {
		font-size: var(--text-sm);
		font-weight: 500;
	}
	.user-menu-email {
		font-size: var(--text-xs);
		color: var(--muted-foreground);
	}
</style>
