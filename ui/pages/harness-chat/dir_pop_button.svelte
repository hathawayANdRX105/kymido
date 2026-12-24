<script lang="ts">
	// 顶栏目录选择 chip：按钮加底部抽屉（Drawer）的组合，供页面经由 pageHeader
	// 的 leading 插槽渲染在外壳头部里；目录选择语义与 dir_picker 一致。
	import * as Drawer from '$kit/drawer/index.js'
	import { DRAWER_BOTTOM_HEIGHT } from '$kit/drawer/index.js'
	import { t } from '$i18n/index.svelte.js'
	import DirPicker from './dir_picker.svelte'
	import { dirLabel } from './view_model.js'

	let {
		triggerClass = '',
		triggerTitle = '',
		triggerTestid = 'harness-header-dir-btn',
		initialPath = '',
		onConfirm,
	}: {
		/** 触发按钮的追加样式（外壳头部里的 chip 形态）。 */
		triggerClass?: string
		triggerTitle?: string
		triggerTestid?: string
		initialPath?: string
		onConfirm: (path: string) => void
	} = $props()

	let open = $state(false)
	const label = $derived(triggerTitle ? dirLabel(triggerTitle) : '~')
</script>

<Drawer.Root bind:open>
	<Drawer.Trigger>
		{#snippet child({ props })}
			<button
				type="button"
				{...props}
				class="inline-flex items-center {triggerClass}"
				title={triggerTitle || label}
				data-testid={triggerTestid}
			>
				<span class="truncate">{label}</span>
			</button>
		{/snippet}
	</Drawer.Trigger>
	<Drawer.Content side="bottom" height={DRAWER_BOTTOM_HEIGHT} class="gap-0 p-0">
		<Drawer.Title class="sr-only">{t('harness.sessions.create.pick_dir')}</Drawer.Title>
		<Drawer.Header title={t('harness.sessions.create.pick_dir')} close={() => (open = false)} />
		<div class="flex min-h-0 flex-1 flex-col">
			<DirPicker close={() => (open = false)} {initialPath} {onConfirm} />
		</div>
	</Drawer.Content>
</Drawer.Root>
