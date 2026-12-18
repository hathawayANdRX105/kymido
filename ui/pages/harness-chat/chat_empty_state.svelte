<script lang="ts">
	// 空状态：标题、说明与建议入口。
	// 建议卡片是 Harness 页面自己的业务内容，因此留在页面目录。
	import { Button } from '$kit/button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { t } from '$i18n/index.svelte.js'

	let { onselect }: { onselect: (text: string) => void } = $props()

	const suggestions = [
		{ icon: 'layers', key: 'chat.suggestion.repo' },
		{ icon: 'route', key: 'chat.suggestion.tests' },
		{ icon: 'cpu', key: 'chat.suggestion.code' },
	] as const
</script>

<div class="mx-auto flex min-h-full w-full max-w-3xl flex-col justify-center px-1 pb-12">
	<h2 class="max-w-xl text-3xl font-semibold tracking-tight text-balance sm:text-4xl">
		{t('chat.empty_title')}
	</h2>
	<p class="mt-3 max-w-lg text-sm leading-6 text-muted-foreground">
		{t('chat.empty_description')}
	</p>

	<div class="mt-7 grid gap-2 sm:grid-cols-3">
		{#each suggestions as suggestion (suggestion.key)}
			<Button
				variant="outline"
				class="group h-auto min-h-24 flex-col items-start justify-start gap-2 p-3.5 text-left whitespace-normal"
				onclick={() => onselect(t(suggestion.key))}
			>
				<span
					class="grid size-7 place-items-center rounded-lg border border-border/70 bg-background text-muted-foreground transition-colors group-hover:text-foreground"
				>
					<Icon name={suggestion.icon} size={14} />
				</span>
				<span class="text-[0.8rem] leading-5 font-normal text-muted-foreground group-hover:text-foreground">
					{t(suggestion.key)}
				</span>
			</Button>
		{/each}
	</div>
</div>
