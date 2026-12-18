<script lang="ts">
	// 会话加载骨架：聊天形状的占位，只属于前端展示，不从 harness 历史反推结构。
	import { Skeleton } from '$kit/skeleton/index.js'
	import { t } from '$i18n/index.svelte.js'
</script>

<div
	class="mx-auto min-h-[420px] w-full max-w-3xl px-1 pt-7"
	aria-busy="true"
	aria-label={t('chat.loading')}
>
	<div class="flex flex-col gap-8 pb-2">
		<div class="flex justify-end">
			<Skeleton class="h-10 w-52 rounded-2xl" />
		</div>
		<div class="space-y-3">
			<div class="flex items-center gap-2">
				<Skeleton class="size-6 rounded-full" />
				<Skeleton class="h-3 w-44" />
			</div>
			<div class="space-y-2.5 pl-8">
				<Skeleton class="h-3 w-full max-w-xl" />
				<Skeleton class="h-3 w-11/12 max-w-lg" />
				<Skeleton class="h-3 w-4/5 max-w-md" />
				<Skeleton class="h-3 w-2/3 max-w-sm" />
			</div>
		</div>
	</div>
</div>
