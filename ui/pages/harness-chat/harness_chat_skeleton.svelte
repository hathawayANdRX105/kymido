<script lang="ts">
	// Harness 聊天页骨架：消息区（空态徽标 + 欢迎语 + 建议卡片）+ 输入框区。
	import { Skeleton } from '$kit/skeleton/index.js'
</script>

<div class="page-skeleton-content flex h-full min-h-0 flex-col">
	<main class="chat-viewport min-h-0 flex-1 overflow-y-auto">
		<div class="mx-auto flex min-h-full w-full max-w-3xl flex-col justify-center px-1 pb-12">
			<div class="mb-5 flex items-center gap-3">
				<Skeleton class="size-10 rounded-2xl" />
				<Skeleton class="h-3 w-24" />
			</div>
			<Skeleton class="h-9 w-full max-w-xl" />
			<Skeleton class="mt-2 h-9 w-3/4 max-w-lg" />
			<Skeleton class="mt-3 h-4 w-full max-w-lg" />
			<Skeleton class="mt-1.5 h-4 w-2/3 max-w-md" />

			<div class="mt-7 grid gap-2 sm:grid-cols-3">
				{#each Array.from({ length: 3 }, (_, index) => index) as card (card)}
					<div class="flex min-h-24 flex-col items-start justify-start gap-2 rounded-xl border p-3.5">
						<Skeleton class="size-7 rounded-lg" />
						<Skeleton class="h-3 w-full" />
						<Skeleton class="h-3 w-2/3" />
					</div>
				{/each}
			</div>
		</div>
	</main>

	<div class="shrink-0 pt-3">
		<div class="mx-auto w-full max-w-3xl">
			<div class="mb-2 flex items-center gap-2 pl-1.5">
				<Skeleton class="size-1.5 rounded-full" />
				<Skeleton class="h-3 w-28" />
			</div>
			<Skeleton class="h-24 w-full rounded-xl" />
			<Skeleton class="mx-auto mt-2 h-3 w-56 max-w-full" />
		</div>
	</div>
</div>

<style>
	.chat-viewport {
		scrollbar-width: none;
	}
	.chat-viewport::-webkit-scrollbar {
		display: none;
	}
</style>