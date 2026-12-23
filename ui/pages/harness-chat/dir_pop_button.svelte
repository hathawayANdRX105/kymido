<script lang="ts">
	// 顶栏目录选择 chip：按钮与目录树 popover 的组合，供页面经由 pageHeader
	// 的 leading 插槽渲染在外壳头部里；目录选择语义与 dir_picker 一致。
	import { Icon } from '$ui/icon/index.js'
	import * as Popover from '$kit/popover/index.js'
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
		/** 触发按钮的追加样式（外壳头部里的 chip 与旧 composer 形态保持一致）。 */
		triggerClass?: string
		triggerTitle?: string
		triggerTestid?: string
		initialPath?: string
		onConfirm: (path: string) => void
	} = $props()

	let open = $state(false)
	const label = $derived(triggerTitle ? dirLabel(triggerTitle) : '~')
</script>

<Popover.Root bind:open>
	<Popover.Trigger>
		{#snippet child({ props })}
			<button
				type="button"
				{...props}
				class="inline-flex items-center {triggerClass}"
				title={triggerTitle || label}
				data-testid={triggerTestid}
			>
				<Icon name="folder" size={13} class="shrink-0" />
				<span class="truncate">{label}</span>
			</button>
		{/snippet}
	</Popover.Trigger>
	<DirPicker bind:open {initialPath} {onConfirm} />
</Popover.Root>
