<script lang="ts">
	// 渠道页（#channels）：中性卡片网格；点整张卡进入编辑。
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
	import type { ChannelCreateRequest, ChannelUpdateRequest } from '$api'
	import { ChannelsStore } from './hooks.svelte.js'
	import type { ChannelRow } from './view_model.js'
	import ChannelCard from './channel_card.svelte'
	import ChannelDialog from './channel_dialog.svelte'

	// 页面状态：数据 store、编辑弹窗句柄与瞬时提示。
	const store = new ChannelsStore()
	let dialog = $state<ReturnType<typeof ChannelDialog>>()
	let notice = $state<string | null>(null)

	// 生命周期：挂载即加载列表。
	onMount(() => {
		store.load()
	})

	// 保存：key 为 null 时创建，否则更新；成功后设置瞬时提示。
	async function save(
		key: string | null,
		body: ChannelCreateRequest | ChannelUpdateRequest,
	): Promise<void> {
		notice = null
		await store.save(key, body)
		notice = key ? t('relay.channels.notice.saved') : t('relay.channels.notice.created')
	}

	// 编辑入口：清空提示后打开编辑弹窗。
	function edit(row: ChannelRow): void {
		notice = null
		dialog?.show(row)
	}

</script>

<SkeletonScope loading={store.loading}>
<div class="space-y-4">
	<!-- 头部行：标题 + 描述 + 统计 | 搜索 | 创建 -->
	<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
		<div class="contents">
			<h1 class="order-1 text-2xl font-semibold tracking-tight">{t('relay.channels.title')}</h1>
			<div class="order-3 basis-full flex flex-wrap items-center gap-3 text-sm">
				<p class="text-muted-foreground">{t('relay.channels.description')}</p>
				<span class="flex items-center gap-3 text-xs">
					<SummaryChip type={t('relay.channels.metric.type_total')} value={store.summary.total} />
					<SummaryChip type={t('relay.channels.metric.type_keys')} value={store.summary.keys} />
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
					placeholder={t('relay.channels.search')}
					bind:value={store.query}
					aria-label={t('relay.channels.search')}
				/>
			</div>
			<Button size="sm" onclick={() => dialog?.show()}>
				<Icon name="plus" size={14} />
				{t('relay.channels.create')}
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
				<Empty.Title class="text-sm">{t('relay.channels.empty')}</Empty.Title>
				<Empty.Description class="text-xs">{t('relay.channels.empty_hint')}</Empty.Description>
			</Empty.Header>
		</Empty.Root>
	{:else}
		{#if store.loading}
			<MasonryLayout>
				{#each { length: 6 } as _, index (index)}
					<MasonryItem>
						<Skeleton class="h-64 w-full rounded-xl" />
					</MasonryItem>
				{/each}
			</MasonryLayout>
		{:else}
		<MasonryLayout>
			{#each store.filtered as channel (channel.key)}
				<MasonryItem>
					<ChannelCard {channel} onedit={edit} />
				</MasonryItem>
			{/each}
		</MasonryLayout>
		{/if}
	{/if}

	<!-- 编辑弹窗：携带预设头、别名与监控数据 -->
	<ChannelDialog
		bind:this={dialog}
		headerPresets={store.headerPresets}
		aliases={store.aliases}
		monitors={store.monitors}
		onsubmit={save}
		onprobe={(channelKey, model) => store.probe(channelKey, model)}
		onprobedraft={(body) => store.probeDraft(body)}
	/>
</div>
</SkeletonScope>
