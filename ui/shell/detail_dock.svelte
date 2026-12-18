<script lang="ts">
	// DetailDock：detail 面为当前面板时显示的 dock。
	//
	// 承载当前记录自己的动作（编辑、删除等）与关闭项。
	import * as Dock from '$kit/dock/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { PageAction } from './page_actions.svelte.js'

	let {
		actions = [],
		onClose,
	}: {
		actions?: PageAction[]
		onClose: () => void
	} = $props()
</script>

<Dock.Root label={t('dock.detail_aria')}>
	{#if actions.length > 0}
		<Dock.Group>
			{#each actions as action (action.id)}
				<Dock.Item
					dockKey={`detail:${action.id}`}
					icon={action.icon}
					label={action.label}
					disabled={action.disabled}
					onclick={() => action.onSelect()}
					testid="dock-detail-action"
				/>
			{/each}
		</Dock.Group>
	{/if}
	<Dock.Group divider={actions.length > 0}>
		<Dock.Item
			dockKey="detail:close"
			icon="x"
			label={t('detail.close')}
			onclick={onClose}
			testid="dock-detail-close"
		/>
	</Dock.Group>
</Dock.Root>
