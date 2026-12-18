<script lang="ts">
	// 渠道卡片 —— 顶部：名称（右角用量）、下一行 base url，再下一行贴紧的
	// 协议 / 密钥数 / 模型数 胶囊（三点各用一色）；其下紧接成功率、缓存率、TPS 三格。
	// 成功率取最近 30 次探针；消费指标来自全时段用量账本汇总。
	// 行间距统一按 theme 顶部规范：组件内部 8px（gap-2）。
	import * as Card from '$kit/card/index.js'
	import { ClickableCard } from '$kit/clickable-card/index.js'
	import { Tag } from '$kit/tag/index.js'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { formatCompact, formatPercent } from '$helper/format.js'
	import type { ChannelRow } from './view_model.js'

	let {
		channel,
		onedit,
	}: {
		channel: ChannelRow
		onedit: (channel: ChannelRow) => void
	} = $props()

	// 渠道协议值 → 胶囊文案；未知值直接显示原始值。
	const PROTOCOLS: Record<string, string> = {
		openai: 'relay.channels.card.protocol.chat',
		'openai-responses': 'relay.channels.card.protocol.response',
		anthropic: 'relay.channels.card.protocol.message',
		claude: 'relay.channels.card.protocol.message',
		gemini: 'relay.channels.card.protocol.gemini',
		passthrough: 'relay.channels.card.protocol.passthrough',
		custom: 'relay.channels.card.protocol.passthrough',
	}

	const protocolLabel = $derived.by(() => {
		const labelKey = PROTOCOLS[channel.channelType]
		return labelKey ? t(labelKey) : channel.channelType
	})
	const keysLabel = $derived(
		formatKey('relay.channels.card.keys_count', {
			count: formatCompact(channel.keyCount),
		}),
	)
	const modelsLabel = $derived(
		formatKey('relay.channels.card.models_count', {
			count: formatCompact(channel.models.length),
		}),
	)
	const tpsLabel = $derived(
		channel.metrics.tps === null
			? '—'
			: formatKey('relay.channels.card.tps_value', {
					value: formatCompact(channel.metrics.tps),
				}),
	)
	const usageLabel = $derived.by(() =>
		channel.metrics.usageTokens === null
			? '—'
			: `${formatCompact(channel.metrics.usageTokens)} ${t('relay.channels.unit.tokens')}`,
	)
</script>

<ClickableCard
	label={t('relay.channels.card.edit_aria')}
	onactivate={() => onedit(channel)}
>
	<Card.Header class="min-w-0">
		<div class="flex min-w-0 flex-col gap-2">
			<div class="flex min-w-0 items-baseline justify-between gap-2">
				<Card.Title class="min-w-0 flex-1 truncate text-base font-medium leading-normal">
					{channel.name}
				</Card.Title>
				<span
					class="shrink-0 whitespace-nowrap text-muted-foreground text-[0.6875rem] tabular-nums"
					title={`${t('relay.channels.card.usage')} · ${t('relay.channels.card.usage_window')}`}
				>
					{usageLabel}
				</span>
			</div>
			<p class="min-w-0 truncate text-muted-foreground text-[0.6875rem]" title={channel.baseUrl}>
				{channel.baseUrl}
			</p>
			<div class="flex min-w-0 flex-wrap items-center gap-2" data-testid="channel-tags">
				<Tag label={protocolLabel} dotClass="bg-success" />
				<Tag label={keysLabel} dotClass="bg-accent-blue" />
				<Tag label={modelsLabel} dotClass="bg-metric-violet" />
			</div>
			<div class="grid grid-cols-3 gap-2">
				<div class="flex min-h-12 flex-col items-center justify-center rounded-md border border-border/60 bg-muted/20 px-2 py-2 text-center" title={t('relay.channels.card.probe_window')}>
					<div class="text-muted-foreground text-[0.65rem]">{t('relay.channels.card.success_rate')}</div>
					<div class="text-xs tabular-nums">{formatPercent(channel.metrics.successRate)}</div>
				</div>
				<div class="flex min-h-12 flex-col items-center justify-center rounded-md border border-border/60 bg-muted/20 px-2 py-2 text-center" title={t('relay.channels.card.usage_window')}>
					<div class="text-muted-foreground text-[0.65rem]">{t('relay.channels.card.cache_rate')}</div>
					<div class="text-xs tabular-nums">{formatPercent(channel.metrics.cacheRate)}</div>
				</div>
				<div class="flex min-h-12 flex-col items-center justify-center rounded-md border border-border/60 bg-muted/20 px-2 py-2 text-center" title={t('relay.channels.card.usage_window')}>
					<div class="text-muted-foreground text-[0.65rem]">{t('relay.channels.card.tps')}</div>
					<div class="text-xs tabular-nums">{tpsLabel}</div>
				</div>
			</div>
		</div>
	</Card.Header>
</ClickableCard>
