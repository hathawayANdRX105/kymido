<script lang="ts">
	// 目录树主体：从 $HOME 起步仅显示子目录（无文件），每个目录后带折叠/展开箭头，
	// 底部提供确定按钮切换当前工作目录。自身不带浮层外壳，由目录 chip 以底部
	// 抽屉（Sheet）承载；数据语义与旧的 Popover 形态一致。
	import { onMount } from 'svelte'
	import { t } from '$i18n/index.svelte.js'
	import { harnessDirs, type HarnessDirEntry } from '$api'
	import { Button } from '$kit/button/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { cn } from '$helper/utils.js'

	let {
		close,
		initialPath = '',
		onConfirm,
	}: {
		/** 选择确认后由主体通知外壳关闭抽屉。 */
		close: () => void
		initialPath?: string
		onConfirm: (path: string) => void
	} = $props()

	let homePath = $state('')
	let selectedPath = $state('')
	let loadingRoot = $state(false)
	let errorText = $state<string | null>(null)

	let childrenByPath = $state<Record<string, HarnessDirEntry[]>>({})
	let expanded = $state<Record<string, boolean>>({})
	let loadingPath = $state<Record<string, boolean>>({})

	// 抽屉关闭即卸载内容；每次打开重新挂载并加载根目录。
	onMount(() => {
		void loadRoot()
	})

	async function loadRoot(): Promise<void> {
		loadingRoot = true
		errorText = null
		try {
			const res = await harnessDirs()
			homePath = res.home
			selectedPath = initialPath || res.path
			childrenByPath = { [res.path]: res.dirs }
			expanded = { [res.path]: true }
		} catch (error) {
			errorText = error instanceof Error ? error.message : String(error)
		} finally {
			loadingRoot = false
		}
	}

	async function toggleDir(path: string, hasChildren: boolean): Promise<void> {
		selectedPath = path
		if (!hasChildren) return
		const next = !expanded[path]
		expanded = { ...expanded, [path]: next }
		if (next && !(path in childrenByPath) && !loadingPath[path]) {
			loadingPath = { ...loadingPath, [path]: true }
			try {
				const res = await harnessDirs(path)
				childrenByPath = { ...childrenByPath, [path]: res.dirs }
			} catch (error) {
				errorText = error instanceof Error ? error.message : String(error)
			} finally {
				loadingPath = { ...loadingPath, [path]: false }
			}
		}
	}

	function confirmSelection(): void {
		if (!selectedPath) return
		onConfirm(selectedPath)
		close()
	}

	const rootEntries = $derived(homePath ? (childrenByPath[homePath] ?? []) : [])
</script>

{#snippet renderTree(entries: HarnessDirEntry[], depth: number)}
	{#each entries as entry (entry.path)}
		{@const isExpanded = expanded[entry.path] === true}
		{@const isSelected = selectedPath === entry.path}
		{@const isLoading = loadingPath[entry.path] === true}
		{@const children = childrenByPath[entry.path] ?? []}
		<div class="flex flex-col">
			<button
				type="button"
				class={cn(
					'flex w-full items-center gap-2 rounded-md p-2 text-left text-sm transition-colors',
					isSelected
						? 'bg-accent text-accent-foreground font-medium'
						: 'text-foreground/85 hover:bg-accent/50',
				)}
				style:padding-left={`${depth * 14 + 8}px`}
				onclick={() => void toggleDir(entry.path, entry.has_children)}
				data-testid="harness-dir-node"
				data-path={entry.path}
			>
				<span class="min-w-0 flex-1 truncate">{entry.name}</span>
				{#if entry.has_children}
					<Icon
						name={isLoading ? 'loader-circle' : isExpanded ? 'chevron-down' : 'chevron-right'}
						size={16}
						class={cn('shrink-0 text-muted-foreground', isLoading && 'animate-spin')}
					/>
				{/if}
			</button>

			{#if isExpanded && children.length > 0}
				<div class="flex flex-col gap-2">
					{@render renderTree(children, depth + 1)}
				</div>
			{/if}
		</div>
	{/each}
{/snippet}

<div class="min-h-0 min-w-0 flex-1 overflow-y-auto p-2" data-testid="harness-dir-tree">
	{#if loadingRoot}
		<div class="flex items-center justify-center gap-2 py-12 text-xs text-muted-foreground">
			<Icon name="loader-circle" size={14} class="animate-spin" />
			<span>{t('harness.sessions.create.loading_dirs')}</span>
		</div>
	{:else if errorText}
		<div class="px-3 py-6 text-center text-xs text-destructive">{errorText}</div>
	{:else if homePath}
		<button
			type="button"
			class={cn(
				'flex w-full items-center gap-2 rounded-md p-2 text-left text-sm transition-colors',
				selectedPath === homePath
					? 'bg-accent text-accent-foreground font-medium'
					: 'text-foreground/85 hover:bg-accent/50',
			)}
			onclick={() => void toggleDir(homePath, true)}
			data-testid="harness-dir-root"
		>
			<span class="min-w-0 flex-1 truncate font-mono">{homePath}</span>
			<Icon
				name={expanded[homePath] ? 'chevron-down' : 'chevron-right'}
				size={16}
				class="shrink-0 text-muted-foreground"
			/>
		</button>
		{#if expanded[homePath]}
			<div class="mt-2 flex flex-col gap-2">
				{@render renderTree(rootEntries, 1)}
			</div>
		{/if}
	{/if}
</div>

<div class="flex min-w-0 shrink-0 items-center justify-between gap-3 border-t border-border px-3 py-2.5">
	<span class="min-w-0 flex-1 truncate font-mono text-[0.7rem] text-muted-foreground">
		{selectedPath}
	</span>
	<Button
		class="shrink-0"
		size="sm"
		disabled={!selectedPath}
		onclick={confirmSelection}
		data-testid="harness-create-confirm"
	>
		{t('common.confirm')}
	</Button>
</div>
