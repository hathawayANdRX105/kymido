
<script lang="ts">
	// 别名页（#aliases）：可搜索的卡片网格，含创建/编辑/删除流程。
	// 删除从编辑弹窗发起，并单独确认。
	import { onMount } from 'svelte'
	import { Button } from '$kit/button/index.js'
	import { Input } from '$kit/input/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { SummaryChip } from '$kit/summary-chip/index.js'
	import { Skeleton, SkeletonScope } from '$kit/skeleton/index.js'
	import { Alert, AlertDescription } from '$kit/alert/index.js'
	import * as Empty from '$kit/empty/index.js'
	import { MasonryLayout, MasonryItem } from '$kit/masonry/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { AliasCreateRequest, AliasUpdateRequest } from '$api'
	import { AliasesStore } from './hooks.svelte.js'
	import type { AliasRow } from './view_model.js'
	import AliasCard from './alias_card.svelte'
	import AliasDialog from './alias_dialog.svelte'
	import AliasCreateDialog from './alias_create_dialog.svelte'
	import AliasDeleteDialog from './alias_delete_dialog.svelte'

	// 页面状态：数据 store、三个弹窗句柄（编辑/创建/删除）与瞬时提示。
	const store = new AliasesStore()
	let dialog = $state<ReturnType<typeof AliasDialog>>()
	let createDialog = $state<ReturnType<typeof AliasCreateDialog>>()
	let deleteDialog = $state<ReturnType<typeof AliasDeleteDialog>>()
	let notice = $state<string | null>(null)

	// 生命周期：挂载后加载；若 URL 带 ?edit=<key> 则直接打开对应
	// 行的编辑弹窗（支持从其他页面深链进入）。
	onMount(() => {
		void store.load().then(() => {
			const query = window.location.hash.split('?', 2)[1]
			if (!query) return
			const key = new URLSearchParams(query).get('edit')
			const alias = store.rows.find((row) => row.key === key)
			if (alias) edit(alias)
		})
	})

	// 写操作三件套：保存/创建/删除均经 store 落库后设置瞬时提示。
async function save(key: string, body: AliasUpdateRequest): Promise<void> {
	await store.save(key, body)
	notice = t('relay.aliases.notice.saved')
}

async function create(body: AliasCreateRequest): Promise<void> {
	notice = null
	await store.create(body)
	notice = t('relay.aliases.notice.created')
}

async function remove(row: AliasRow): Promise<void> {
	notice = null
	await store.remove(row.key)
	notice = t('relay.aliases.notice.deleted')
}

	// 弹窗触发：编辑与删除确认分别委托对应弹窗组件。
function edit(row: AliasRow): void {
	dialog?.show(row)
}

function confirmDelete(row: AliasRow): void {
	deleteDialog?.show(row)
}
</script>

<SkeletonScope loading={store.loading}>
<div class="space-y-4">
	<!-- 头部行：标题 + 描述 + 总量统计 | 搜索 | 创建 -->
	<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
		<div class="contents">
			<h1 class="order-1 text-2xl font-semibold tracking-tight">{t('relay.aliases.title')}</h1>
			<div class="order-3 basis-full flex flex-wrap items-center gap-3 text-sm">
				<p class="text-muted-foreground">{t('relay.aliases.description')}</p>
				<span class="flex items-center gap-3 text-xs">
					<SummaryChip type={t('relay.aliases.metric.type_total')} value={store.summary.total} />
				</span>
			</div>
		</div>
		<div class="order-2 flex items-center gap-2">
			<div class="relative">
				<Icon
					name="search"
					size={14}
					class="text-muted-foreground pointer-events-none absolute start-2.5 top-1/2 -translate-y-1/2"
				/>
				<Input
					class="h-8 ps-8"
					wrapperClass="w-56"
					placeholder={t('relay.aliases.search')}
					bind:value={store.query}
					aria-label={t('relay.aliases.search')}
				/>
			</div>
			<Button size="sm" onclick={() => createDialog?.show()}>
				<Icon name="plus" size={14} />
				{t('relay.aliases.create')}
			</Button>
		</div>
	</div>

	<!-- 瞬时提示（成功）与错误提示 -->
	{#if notice}
		<Alert>
			<Icon name="check" size={16} />
			<AlertDescription>{notice}</AlertDescription>
		</Alert>
	{/if}

	{#if store.error}
		<Alert variant="destructive">
			<Icon name="alert-circle" size={16} />
			<AlertDescription>{store.error}</AlertDescription>
		</Alert>
	{/if}

	<!-- 主体分支：空状态 -> 骨架屏 -> 卡片瀑布流 -->
	{#if !store.loading && store.filtered.length === 0}
		<Empty.Root class="border">
			<Empty.Header>
				<Empty.Title class="text-sm">{t('relay.aliases.empty')}</Empty.Title>
				<Empty.Description class="text-xs">{t('relay.aliases.empty_hint')}</Empty.Description>
			</Empty.Header>
		</Empty.Root>
	{:else}
		{#if store.loading}
			<MasonryLayout>
				{#each { length: 6 } as _, index (index)}
					<MasonryItem>
						<Skeleton class="h-80 w-full rounded-xl" />
					</MasonryItem>
				{/each}
			</MasonryLayout>
		{:else}
		<MasonryLayout>
			{#each store.filtered as alias (alias.key)}
				<MasonryItem>
					<AliasCard {alias} onedit={edit} />
				</MasonryItem>
			{/each}
		</MasonryLayout>
		{/if}
	{/if}

	<!-- 三个弹窗：编辑（含路由）、创建、删除确认 -->
	<AliasDialog bind:this={dialog} channels={store.channels} onsubmit={save} ondelete={confirmDelete} />
	<AliasCreateDialog bind:this={createDialog} onsubmit={create} />
	<AliasDeleteDialog bind:this={deleteDialog} onconfirm={remove} />
</div>
</SkeletonScope>
