<script lang="ts">
	// PanelTree —— 纵向面板栈：每层一块面板（上方累积的路径按钮 + 下方横向子选项）。
	// 点有子项的子项就在下方展开一层；点路径段或已展开的子项收回到那一层。
	// 数据源通过 root + loadChildren 注入，不绑定目录或任何业务 DTO。
	import { onMount, tick } from 'svelte'
	import { SvelteMap } from 'svelte/reactivity'
	import { cn } from '$helper/utils.js'
	import { Button } from '$kit/button/index.js'
	import { ChoiceButton } from '$kit/form/index.js'
	import { pathSegmentsUnder, type PanelTreeNode, type PanelTreeTone } from './panel_tree_model.js'

	let {
		root,
		activePath = null,
		loadChildren,
		leafLabel = '',
		onpick,
		onchange,
		testid = 'panel-tree',
	}: {
		root: PanelTreeNode
		/** 受控的当前路径；变化时把链展开到该路径（若在 root 之下）。 */
		activePath?: string | null
		loadChildren?: (node: PanelTreeNode) => Promise<PanelTreeNode[]>
		/** 某层没有子项时显示的说明；留空则不渲染。 */
		leafLabel?: string
		onpick?: (node: PanelTreeNode, depth: number) => void
		onchange?: (chain: PanelTreeNode[]) => void
		testid?: string
	} = $props()

	let chain = $state<string[]>([])
	let nodes = $state<Record<string, PanelTreeNode>>({})
	let loading = $state<Record<string, boolean>>({})
	let mount = $state<HTMLElement | null>(null)
	// 同一节点的加载进行中去重（快速连点、activePath 与点击同时触发时复用结果）。
	const inflight = new SvelteMap<string, Promise<PanelTreeNode[]>>()
	// 受控展开的代币：activePath 变化时使旧展开作废，避免慢响应回来覆盖新路径。
	let expandToken = 0

	const rootId = $derived(root.id)

	function labelOf(id: string): string {
		const idx = id.lastIndexOf('/')
		return idx >= 0 && idx < id.length - 1 ? id.slice(idx + 1) : id
	}

	function nodeOf(id: string): PanelTreeNode {
		return nodes[id] ?? { id, label: id === rootId ? root.label : labelOf(id) }
	}

	function currentNodes(): PanelTreeNode[] {
		return chain.map(nodeOf)
	}

	/** 加载某节点的子项（缓存）；已在 nodes 里就不重复请求，进行中的请求复用。 */
	async function ensureChildren(node: PanelTreeNode): Promise<PanelTreeNode[]> {
		const known = nodes[node.id]
		if (known?.children) return known.children
		const running = inflight.get(node.id)
		if (running) return running
		if (!loadChildren) return []
		const pending = loadChildren(node)
		inflight.set(node.id, pending)
		loading = { ...loading, [node.id]: true }
		try {
			const children = await pending
			const next = { ...nodes }
			for (const child of children) next[child.id] = child
			next[node.id] = { ...nodeOf(node.id), ...node, children }
			nodes = next
			return children
		} catch {
			// 加载失败时按空子项处理；错误文案由调用方的加载函数自行上报。
			nodes = { ...nodes, [node.id]: { ...nodeOf(node.id), ...node, children: [] } }
			return []
		} finally {
			inflight.delete(node.id)
			const rest = { ...loading }
			delete rest[node.id]
			loading = rest
		}
	}

	/** 点路径段：收回到那一层。 */
	function jump(depth: number): void {
		if (depth >= chain.length - 1) return
		chain = chain.slice(0, depth + 1)
		onpick?.(nodeOf(chain[depth]), depth)
		onchange?.(currentNodes())
	}

	/** 点某一层的选项：已展开就收回，否则展开一层（叶子只通知选中，不开面板）。 */
	async function pick(id: string, depth: number): Promise<void> {
		const node = nodeOf(id)
		onpick?.(node, depth)
		const prefix = chain.slice(0, depth + 1)
		if (chain[depth + 1] === id) {
			chain = prefix
			onchange?.(currentNodes())
			return
		}
		if (node.hasChildren === false) {
			onchange?.(currentNodes())
			return
		}
		const children = await ensureChildren(node)
		if (children.length === 0) {
			onchange?.(currentNodes())
			return
		}
		chain = [...prefix, id]
		scrollPathsToEnd()
		onchange?.(currentNodes())
		await tick()
		mount
			?.querySelector<HTMLElement>(`[data-depth="${depth + 1}"]`)
			?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
	}

	/** 把链展开到指定路径；路径不在 root 之下时保持不动。慢响应作废（token）。 */
	async function expandTo(path: string): Promise<void> {
		const token = ++expandToken
		const segments = pathSegmentsUnder(rootId, path)
		if (!segments) return
		if (segments.length === 0) {
			if (chain.length > 1) {
				chain = [rootId]
				onchange?.(currentNodes())
			}
			return
		}
		if (chain[chain.length - 1] === path) return
		const next = [rootId]
		let parent = nodeOf(rootId)
		for (const segment of segments) {
			const children = await ensureChildren(parent)
			if (token !== expandToken) return
			const child = children.find((item) => item.id === segment.id)
			// 叶子（hasChildren=false）只选中，不占一层空面板。
			if (!child || child.hasChildren === false) break
			next.push(child.id)
			parent = child
		}
		if (token !== expandToken) return
		// 最后一层刚压进链，它的子项还没取过：补一次，面板才有选项可点。
		await ensureChildren(parent)
		if (token !== expandToken) return
		if (next.length === chain.length && next.every((id, i) => id === chain[i])) return
		chain = next
		scrollPathsToEnd()
		onchange?.(currentNodes())
	}

	/** 路径行横向滚动到最右，保证当前段可见。 */
	function scrollPathsToEnd(): void {
		void tick().then(() => {
			mount?.querySelectorAll<HTMLElement>('.pt-path-scroll').forEach((el) => {
				el.scrollLeft = el.scrollWidth
			})
		})
	}

	onMount(() => {
		nodes = { [root.id]: root }
		chain = [root.id]
		void ensureChildren(nodeOf(rootId))
	})

	// 受控路径变化（如点了「最近使用」的目录）时把树展开到那里。
	let lastActive: string | null = null
	$effect(() => {
		const path = activePath
		if (!path || path === lastActive) return
		lastActive = path
		void expandTo(path)
	})

	const toneClass: Record<PanelTreeTone, string> = {
		danger: 'bg-destructive',
		warn: 'bg-chart-3',
		ok: 'bg-success',
	}
</script>

<div bind:this={mount} class="flex flex-col gap-3" data-testid={testid}>
	{#each chain as id, depth (id)}
		{@const node = nodeOf(id)}
		{@const options = node.children ?? []}
		{@const isRoot = depth === 0}
		{@const isLast = depth === chain.length - 1}
		<section class="flex flex-col" data-depth={depth}>
			<!-- 路径行：累积的路径按钮，横向滚动，当前段高亮。 -->
			<div class="pt-path mb-1 flex flex-wrap items-center gap-y-0 overflow-x-auto">
				{#each chain.slice(0, depth + 1) as segId, i (segId)}
					<!-- 段与它后面的斜杠是一组：换行发生在斜杠之后。 -->
					<span class="inline-flex items-baseline whitespace-nowrap">
						<Button
							type="button"
							variant="link"
							size="sm"
							class={cn(
								'h-7 rounded-md px-1.5 font-mono text-xs',
								i === depth
									? 'font-semibold text-foreground no-underline hover:no-underline'
									: 'text-muted-foreground hover:text-foreground',
							)}
							aria-current={i === depth ? 'true' : undefined}
							data-testid="panel-tree-path"
							onclick={() => jump(i)}
						>
							<span class="text-left leading-tight">{nodeOf(segId).label}</span>
						</Button>
						{#if i < depth}
							<span class="pt-sep font-mono text-xs text-muted-foreground" aria-hidden="true">/</span>
						{/if}
					</span>
				{/each}
			</div>
			<!-- 子选项：嵌套层左侧有竖线（当前层高亮），竖线不包路径行。 -->
			<div
				class={cn(
					'flex flex-wrap gap-1.5',
					!isRoot && 'pt-rail ml-0.5 pl-2.5',
					!isRoot && isLast && 'pt-rail-current',
				)}
			>
				{#if loading[id]}
					<span class="px-0.5 py-1 text-xs text-muted-foreground">…</span>
				{:else if options.length === 0}
					{#if leafLabel}
						<p class="px-0.5 py-1 text-xs text-muted-foreground">{leafLabel}</p>
					{/if}
				{:else}
					{#each options as child (child.id)}
						{@const open = chain[depth + 1] === child.id}
						{@const selected = activePath === child.id}
						<ChoiceButton
							label={child.label}
							selected={selected || open}
							class="max-w-full min-w-0 shrink grow-0 gap-1.5"
							labelClass="truncate max-w-40"
							title={child.label}
							data-open={open}
							data-testid="panel-tree-option"
							onclick={() => void pick(child.id, depth)}
						>
							{#if child.tone}
								<span
									class={cn('size-2 shrink-0 rounded-full', toneClass[child.tone])}
									aria-hidden="true"
								></span>
							{/if}
						</ChoiceButton>
					{/each}
				{/if}
			</div>
		</section>
	{/each}
</div>

<style>
	/* 路径行：长了就换行，段间距为 0，斜杠贴住两段。 */
	.pt-path .pt-sep {
		margin: 0 -6px;
	}
	/* 子选项左侧竖线：1px 绝对定位伪元素（不回流不抖），颜色随主题与当前层变化，不用蓝紫。 */
	.pt-rail {
		position: relative;
	}
	.pt-rail::before {
		content: '';
		position: absolute;
		left: 0;
		top: 0;
		bottom: 0;
		width: 1px;
		pointer-events: none;
		background: hsl(0 0% 100% / 0.55);
		transition: background-color 0.15s ease;
	}
	:global([data-theme='light']) .pt-rail::before {
		background: hsl(0 0% 0% / 0.28);
	}
	/* 当前层聚焦：同 1px 只加深（深色近白、浅色近黑），不加粗避免抖动。 */
	.pt-rail-current::before {
		background: hsl(0 0% 100% / 0.92);
	}
	:global([data-theme='light']) .pt-rail-current::before {
		background: hsl(0 0% 0% / 0.72);
	}
</style>
