<script lang="ts">
	// 别名卡片 —— 三行（内部间距 8px，按 theme 顶部规范）：身份行（图标 + 名称，
	// 右角 StatusDot 表示启用（成功绿 / 停用灰）、计数胶囊（渠道 / 模型 / 分层策略 同行，
	// 三点各一色）、底部描述（最多 3 行，超出省略）。
	import * as Card from '$kit/card/index.js'
	import { ClickableCard } from '$kit/clickable-card/index.js'
	import { Tag } from '$kit/tag/index.js'
	import { StatusDot } from '$kit/status-dot/index.js'
	import { LlmIcon, modelIcon } from '$ui/icon/index.js'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import type { AliasRow } from './view_model.js'

let { alias, onedit }: { alias: AliasRow; onedit: (alias: AliasRow) => void } = $props()

	const channelsLabel = $derived.by(() =>
		formatKey('relay.aliases.card.channels_count', { count: alias.channels.length }),
	)
	const modelsLabel = $derived.by(() => {
		const names = new Set<string>()
		for (const channel of alias.channels) {
			for (const upstream of channel.upstreams) names.add(upstream)
		}
		return formatKey('relay.aliases.card.models_count', { count: names.size })
	})
	// 分层策略胶囊文案（不带数量）；无路由时显示破折号。
	const strategyLabel = $derived.by(() => {
		const routing = alias.routing
		if (!routing) return '—'
		return t(
			routing.strategy === 'priority'
				? 'relay.aliases.routing.priority_label'
				: 'relay.aliases.routing.context_label',
		)
	})
	const strategyDotClass = $derived.by(() =>
		alias.routing ? 'bg-metric-violet' : 'bg-muted-foreground',
	)
</script>

<ClickableCard
	label={t('relay.aliases.card.edit_aria')}
	onactivate={() => onedit(alias)}
>
	<Card.Header class="min-w-0">
		<div class="flex min-w-0 flex-col gap-2">
			<div class="flex min-w-0 items-center justify-between gap-2">
				<div class="flex min-w-0 flex-1 items-center gap-2">
					<span class="grid size-7 shrink-0 place-items-center" aria-hidden="true">
						<LlmIcon name={modelIcon(alias.llmIcon, alias.name, alias.owner)} size={18} />
					</span>
					<Card.Title class="min-w-0 flex-1 truncate font-mono text-base font-medium leading-normal">{alias.name}</Card.Title>
				</div>
				<StatusDot
					state={alias.enabled ? 'on' : 'off'}
					label={alias.enabled ? t('relay.common.enabled') : t('relay.common.disabled')}
				/>
			</div>

			<div class="flex min-w-0 flex-wrap items-center gap-2">
				<Tag label={channelsLabel} dotClass="bg-metric-cyan" />
				<Tag label={modelsLabel} dotClass="bg-metric-yellow" />
				<Tag label={strategyLabel} dotClass={strategyDotClass} />
			</div>

			{#if alias.description}
				<p class="alias-description min-w-0 text-muted-foreground text-xs" title={alias.description}>{alias.description}</p>
			{/if}
		</div>
	</Card.Header>
</ClickableCard>

<style>
	.alias-description { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; line-clamp: 3; overflow: hidden; line-height: 1.5; }
</style>
