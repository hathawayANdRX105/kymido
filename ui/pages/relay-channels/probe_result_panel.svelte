<script lang="ts">
	// 测活回复面板：结果状态、模型、耗时与模型回复（或错误信息）。
	// 只负责展示：result 为一次探活响应，error 为请求本身的失败（未拿到响应）。
	import { Badge } from '$kit/badge/index.js'
	import { t } from '$i18n/index.svelte.js'
	import type { MonitorProbeResultDto } from '$api'

	let {
		result = null,
		error = null,
	}: {
		result?: MonitorProbeResultDto | null
		error?: string | null
	} = $props()
</script>

{#if result}
	<div class="flex flex-col gap-2 border-l-2 py-0.5 text-xs {result.ok ? 'border-foreground/60' : 'border-destructive'}" data-testid="probe-result">
		<div class="flex items-center gap-1.5">
			<Badge variant={result.ok ? 'outline' : 'destructive'} class="px-1.5 py-0">
				{result.ok ? 'OK' : 'ERR'}
			</Badge>
			<span class="font-mono">{result.status_code}</span>
			<span class="min-w-0 flex-1 truncate font-mono text-muted-foreground">{result.model}</span>
			<span class="shrink-0 text-muted-foreground tabular-nums">{result.latency_ms} ms</span>
		</div>
		{#if result.reply}
			<div class="flex flex-col gap-1">
				<span class="text-muted-foreground">{t('relay.channels.form.probe_reply')}</span>
				<pre class="max-h-64 overflow-y-auto whitespace-pre-wrap break-all rounded-md bg-muted/40 px-2 py-1.5 font-mono">{result.reply}</pre>
			</div>
		{/if}
		{#if result.error_msg}
			<pre class="max-h-40 overflow-y-auto whitespace-pre-wrap break-all font-mono text-destructive">{result.error_msg}</pre>
		{/if}
	</div>
{:else if error}
	<div class="border-l-2 border-destructive py-0.5 text-xs text-destructive" data-testid="probe-result">
		{error}
	</div>
{/if}
