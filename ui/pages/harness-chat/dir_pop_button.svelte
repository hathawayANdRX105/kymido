<script lang="ts">
	// 顶栏目录选择 chip：按钮加底部抽屉（Sheet）的组合，供页面经由 pageHeader
	// 的 leading 插槽渲染在外壳头部里；目录选择语义与 dir_picker 一致。
	import * as Sheet from '$kit/sheet/index.js'
	import { SHEET_BOTTOM_HEIGHT } from '$kit/sheet/index.js'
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

<Sheet.Root bind:open>
	<Sheet.Trigger>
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
	</Sheet.Trigger>
	<Sheet.Content side="bottom" showCloseButton={false} bottomHeight={SHEET_BOTTOM_HEIGHT} close={() => (open = false)} class="gap-0 p-0">
		<!-- pt-6 让出 grabber（top-2 + h-1）的竖向空间。 -->
		<Sheet.Header class="border-b px-4 pb-2.5 pt-6">
			<Sheet.Title class="text-sm font-medium">{t('harness.sessions.create.pick_dir')}</Sheet.Title>
		</Sheet.Header>
		<div class="flex min-h-0 flex-1 flex-col">
			<DirPicker close={() => (open = false)} {initialPath} {onConfirm} />
		</div>
	</Sheet.Content>
</Sheet.Root>
