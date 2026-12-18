<!--
筛选菜单以紧凑的模型网格为主体，同渠道模型保持四向连通，其他渠道可以继续填满凹口。
布局由 grid_layout 分配格子，grid_outline 从格子归属推导渠道轮廓，组件负责交互与响应式尺寸。
搜索与厂商筛选共用底部工具区并互斥展开，批量操作只作用于当前筛选结果。
移动端以图标收起工具文字，并按可见视口居中菜单，保留模型浏览空间。
-->
<script lang="ts" module>
	// 分组模型选择器；分组和选项均由调用方提供。
	export type RailComboOption = { value: string; label: string; detail?: string; disabled?: boolean }
	export type RailComboGroup = { value: string; label: string; shortLabel: string; icon?: string; options: RailComboOption[] }
</script>

<script lang="ts">
	// 模型选择菜单：主体是分组的模型卡片；搜索、厂商筛选和批量操作
	// 都收在底部工具条里，避免顶部占用浏览空间。
	import { createSubscriber, MediaQuery } from 'svelte/reactivity'
	import * as Popover from '$kit/popover/index.js'
	import { Button } from '$kit/button/index.js'
	import { Input } from '$kit/input/index.js'
	import { Icon } from '$ui/icon/index.js'
	import type { LlmIconName } from '$ui/icon/index.js'
	import { ChoiceButton, MultiSelectEditor } from '$kit/form/index.js'
	import {
		EditorBeam,
		editorFocusClass,
		editorHoverClass,
		editorReducedFocusClass,
		editorSelectedClass,
	} from '$kit/beam/index.js'
	import { cn } from '$helper/utils.js'
	import { traceGridOutlines } from './grid_outline.js'
	import { packGridGroups } from './grid_layout.js'

	// 厂商表：筛选用的 token 关键词与图标。
	type Vendor = { id: string; label: string; icon: LlmIconName; tokens: string[] }

	const vendors: Vendor[] = [
		{ id: 'gpt', label: 'GPT', icon: 'gpt', tokens: ['gpt', 'openai', 'chatgpt', 'o1', 'o3', 'o4'] },
		{ id: 'claude', label: 'Claude', icon: 'claude', tokens: ['claude', 'anthropic'] },
		{ id: 'gemini', label: 'Gemini', icon: 'gemini', tokens: ['gemini', 'google', 'bard'] },
		{ id: 'deepseek', label: 'DeepSeek', icon: 'deepseek', tokens: ['deepseek'] },
		{ id: 'glm', label: 'GLM', icon: 'glm', tokens: ['glm', 'z.ai', 'zhipu'] },
		{ id: 'kimi', label: 'Kimi', icon: 'kimi', tokens: ['kimi', 'moonshot'] },
		{ id: 'qwen', label: 'Qwen', icon: 'qwen', tokens: ['qwen', 'tongyi'] },
		{ id: 'llama', label: 'Llama', icon: 'llama', tokens: ['llama', 'meta'] },
		{ id: 'mistral', label: 'Mistral', icon: 'mistral', tokens: ['mistral', 'mixtral'] },
		{ id: 'grok', label: 'Grok', icon: 'grok', tokens: ['grok', 'xai'] },
		{ id: 'yi', label: 'Yi', icon: 'yi', tokens: ['yi', '01ai'] },
	]

	// 组件属性：分组数据、文案、菜单锚点与选中回调。
	let { groups, label, searchLabel, emptyLabel, selectAllLabel = 'Select matching', clearSelectionLabel = 'Clear matching', filterLabel = 'Filter', anchorX = null, disabled = false, compact = false, onselect }: {
		groups: RailComboGroup[]
		label: string
		searchLabel: string
		emptyLabel: string
		selectAllLabel?: string
		clearSelectionLabel?: string
		filterLabel?: string
		/** 菜单水平锚点（视口坐标），用于在宽面板里居中而不是贴住触发按钮。 */
		anchorX?: number | null
		disabled?: boolean
		/** 只显示加号图标，文字留给 aria-label。 */
		compact?: boolean
		onselect: (value: string) => void
	} = $props()

	// 状态：弹层开关、搜索词、工具区互斥展开、厂商筛选与 DOM 引用。
	let open = $state(false)
	let query = $state('')
	let tool = $state<'search' | 'filter' | null>(null)
	let selectedVendors = $state<string[]>([])
	let triggerEl: HTMLElement | null = $state(null)
	let searchInput: HTMLInputElement | null = $state(null)
	let toolbarHeight = $state(0)
	let listWidth = $state(0)
	const mobile = new MediaQuery('(max-width: 639px), (hover: none) and (pointer: coarse)')

	// 视口订阅与派生：移动端菜单按可见视口居中定位。
	// 键盘和浏览器工具栏改变可见区域时，移动端菜单继续在可见区域内居中。
	const subscribeViewport = createSubscriber((update) => {
		const visual = window.visualViewport
		visual?.addEventListener('resize', update)
		visual?.addEventListener('scroll', update)
		window.addEventListener('resize', update)
		return () => {
			visual?.removeEventListener('resize', update)
			visual?.removeEventListener('scroll', update)
			window.removeEventListener('resize', update)
		}
	})
	const viewport = $derived.by(() => {
		if (!open || !mobile.current) return { width: 0, height: 0, left: 0, top: 0 }
		subscribeViewport()
		const visual = window.visualViewport
		return {
			width: visual?.width ?? window.innerWidth,
			height: visual?.height ?? window.innerHeight,
			left: visual?.offsetLeft ?? 0,
			top: visual?.offsetTop ?? 0,
		}
	})

	type PlacedCell = { groupIndex: number; option: RailComboOption; row: number; col: number; label: boolean }

	// 网格布局：列数、格子排布与渠道轮廓/标签都由同一套几何推导。
	const columns = $derived(Math.max(2, Math.min(6, Math.floor((listWidth || 500) / 128))))

	// 连续填满网格，只允许最后一行有空位；每个渠道沿路径保持四向连通。
	const layout = $derived.by(() => {
		const packed = packGridGroups(filteredGroups.map((group) => group.options.length), columns)
		const placed: PlacedCell[] = filteredGroups.flatMap((group, groupIndex) =>
			group.options.map((option, index) => ({
				groupIndex,
				option,
				...packed.groups[groupIndex]![index]!,
				label: index === 0,
			})),
		)
		return { placed, cells: packed.cells, rows: packed.rows }
	})

	// 渠道 outline 与渠道名都由同一套网格几何推导。
	const boundary = $derived.by(() => {
		const gapX = 16
		const gapY = 16
		const cellHeight = 40
		const cellWidth = listWidth > 0 ? (listWidth - 16 - gapX * (columns - 1)) / columns : 120
		const stepX = cellWidth + gapX
		const stepY = cellHeight + gapY
		const outlines = traceGridOutlines(layout.cells, {
			cellWidth,
			cellHeight,
			gapX,
			gapY,
			originX: 8 - gapX / 2,
			originY: 20 - gapY / 2,
			separation: 8,
			cornerRadius: 4,
		})
		const labels = layout.placed.filter((cell) => cell.label).map((cell) => {
			let span = 1
			while (layout.cells.get(`${cell.row},${cell.col + span}`) === cell.groupIndex) span += 1
			return {
				groupIndex: cell.groupIndex,
				x: 8 - gapX / 2 + cell.col * stepX,
				y: 20 + cell.row * stepY - gapY / 2 - 4 + (layout.cells.has(`${cell.row - 1},${cell.col}`) ? 4 : 0),
				width: span * cellWidth + (span - 1) * gapX,
			}
		})
		return {
			outlines,
			labels,
			width: listWidth,
			height: 20 + layout.rows * cellHeight + Math.max(0, layout.rows - 1) * gapY + 8,
		}
	})

	// 菜单锚点：移动端取视口中心，桌面端按 anchorX 在视口内收敛。
	const menuAnchor = $derived.by(() => {
		const element = triggerEl
		if (!element) return undefined
		if (mobile.current) {
			const visible = viewport
			return {
				getBoundingClientRect: () => {
					const width = visible.width || window.innerWidth
					const height = visible.height || window.innerHeight
					const menuHeight = Math.min(448, Math.max(0, height - 32))
					return new DOMRect(visible.left + width / 2, visible.top + (height - menuHeight) / 2, 0, 0)
				},
			}
		}
		const targetX = anchorX
		if (targetX == null) return element
		return {
			getBoundingClientRect: () => {
				const rect = element.getBoundingClientRect()
				const width = Math.min(544, Math.max(0, window.innerWidth - 32))
				const minCenter = 16 + width / 2
				const maxCenter = window.innerWidth - 16 - width / 2
				const centerX = Math.min(Math.max(targetX, minCenter), maxCenter)
				return new DOMRect(centerX, rect.top, 0, rect.height)
			},
		}
	})

	// 过滤与派生：搜索/厂商过滤、批量选中与清空的目标集合。
	function normalize(text: string): string {
		return text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim()
	}

	function matchesVendors(label: string): boolean {
		if (selectedVendors.length === 0) return true
		const text = normalize(label)
		return selectedVendors.some((id) => vendors.find((vendor) => vendor.id === id)?.tokens.some((token) => text.includes(token)))
	}

	const filteredGroups = $derived.by(() => {
		const q = tool === 'search' ? normalize(query) : ''
		return groups
			.map((group) => ({
				...group,
				options: group.options.filter((option) => {
					const text = normalize(`${option.label} ${option.detail ?? ''} ${group.label}`)
					return (!q || text.includes(q)) && matchesVendors(option.label)
				}),
			}))
			.filter((group) => group.options.length > 0)
	})

	// 效果与动作：搜索展开自动聚焦、选项点击与批量操作、工具区互斥切换。
	$effect(() => {
		if (tool !== 'search') return
		const frame = requestAnimationFrame(() => searchInput?.focus())
		return () => cancelAnimationFrame(frame)
	})

	const matchingOptions = $derived(filteredGroups.flatMap((group) => group.options))
	const canSelectMatches = $derived(matchingOptions.some((option) => !option.disabled))
	const canClearMatches = $derived(matchingOptions.some((option) => option.disabled))

	function select(value: string): void {
		onselect(value)
	}

	function selectMatches(): void {
		for (const option of matchingOptions) {
			if (!option.disabled) onselect(option.value)
		}
	}

	function clearMatches(): void {
		for (const option of matchingOptions) {
			if (option.disabled) onselect(option.value)
		}
	}

	function toggleTool(next: 'search' | 'filter'): void {
		tool = tool === next ? null : next
		if (tool !== 'search') query = ''
	}
</script>

{#snippet toolButton({ label, icon, pressed, disabled = false, onPress }: { label: string; icon: 'search' | 'filter' | 'check' | 'x'; pressed?: boolean; disabled?: boolean; onPress: () => void })}
	<EditorBeam enabled={!disabled} active={pressed ?? false} class="shrink-0">
		<Button
			variant="ghost"
			size="icon-sm"
			class={cn('rounded-md p-0 outline-none', editorFocusClass, editorHoverClass, editorReducedFocusClass, pressed && editorSelectedClass)}
			aria-label={label}
			title={label}
			aria-pressed={pressed}
			{disabled}
			onclick={onPress}
		>
			<Icon name={icon} size={14} />
		</Button>
	</EditorBeam>
{/snippet}

<!-- 触发按钮：compact 模式只显示加号图标。 -->
<Popover.Root bind:open>
	<Popover.Trigger aria-label={label} {disabled}>
		{#snippet child({ props }: { props: Record<string, unknown> })}
			<Button {...props} bind:ref={triggerEl} variant={compact ? 'ghost' : 'outline'} size={compact ? 'icon-sm' : 'sm'} class={compact ? 'rounded-md p-0' : ''} aria-label={label} title={label}>
				<Icon name="plus" size={14} />{#if !compact}{label}{/if}
			</Button>
		{/snippet}
	</Popover.Trigger>
	<Popover.Portal>
		<Popover.Content align="center" side="bottom" sideOffset={mobile.current ? 0 : 6} collisionPadding={16} strategy="fixed" customAnchor={menuAnchor} onOpenAutoFocus={(event) => event.preventDefault()} style={mobile.current ? `height: ${Math.min(448, Math.max(0, viewport.height - 32)) || 448}px` : undefined} class="bg-popover text-popover-foreground relative z-50 h-[28rem] w-[34rem] max-h-[var(--bits-popover-content-available-height)] max-w-[calc(100vw-2rem)] overflow-hidden rounded-xl border p-0 shadow-lg outline-none">
			<!-- 模型网格区：轮廓 SVG 与渠道标签绝对定位叠在格子下层/上层，格子承载选项。 -->
			<div class="flex h-full flex-col">
				<div class="min-h-0 flex-1 overflow-y-auto p-2 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden" style:padding-bottom={`${toolbarHeight + 8}px`}>
					{#if filteredGroups.length === 0}
						<p class="text-muted-foreground px-3 py-8 text-center text-xs">{emptyLabel}</p>
					{/if}
					<div
						bind:clientWidth={listWidth}
						class="relative grid gap-4 px-2 pt-5 pb-2"
						style:grid-template-columns={`repeat(${columns}, minmax(0, 1fr))`}
						style:grid-auto-rows="2.5rem"
					>
						<svg class="pointer-events-none absolute start-0 top-0 z-[1] overflow-visible" width={boundary.width} height={boundary.height} aria-hidden="true">
							{#each boundary.outlines as outline (outline.group)}
								{@const channel = filteredGroups[outline.group]!}
								<path d={outline.path} fill="none" stroke="currentColor" stroke-width="0.5" stroke-linejoin="round" vector-effect="non-scaling-stroke" class="text-primary" opacity="0.12" data-channel-outline={channel.value} />
							{/each}
						</svg>
						{#each boundary.labels as channelLabel (channelLabel.groupIndex)}
							<span
								class="bg-popover text-muted-foreground absolute z-[4] h-3 truncate px-1 text-[10px] leading-3"
								role="group"
								aria-label={filteredGroups[channelLabel.groupIndex]?.label}
								style:left={`${channelLabel.x}px`}
								style:top={`${channelLabel.y}px`}
								style:max-width={`${channelLabel.width}px`}
								title={filteredGroups[channelLabel.groupIndex]?.label}
							>{filteredGroups[channelLabel.groupIndex]?.label}</span>
						{/each}
						{#each layout.placed as cell (cell.groupIndex + ':' + cell.option.value)}
							{@const group = filteredGroups[cell.groupIndex]!}
							<div
								class="relative z-[2] h-10 min-w-0 rounded-sm"
								data-route-cell={cell.option.value}
								style:grid-column={`${cell.col + 1}`}
								style:grid-row={`${cell.row + 1}`}
							>
								<ChoiceButton
									label={cell.option.label}
									selected={!!cell.option.disabled}
									{disabled}
									activateOnHover
									showCheck={false}
									title={cell.option.label}
									aria-label={`${cell.option.label} (${group.label})`}
									data-channel={group.value}
									labelClass="line-clamp-2 whitespace-normal text-start text-[10px] leading-tight [overflow-wrap:anywhere]"
									class="rail-model-option h-10 w-full min-w-0 rounded-sm border-transparent px-1.5 text-left hover:border-transparent focus-visible:border-transparent light:hover:shadow-none light:focus-visible:shadow-none"
									onclick={() => select(cell.option.value)}
								/>
							</div>
						{/each}
					</div>
				</div>
			<!-- 底部工具条：搜索/厂商筛选互斥展开，右侧批量操作按钮；高度回传给列表留白。 -->
				<div class="bg-muted absolute inset-x-0 bottom-0 z-10 border-t" bind:clientHeight={toolbarHeight}>
					{#if tool === 'search'}
						<div class="p-2 pb-0">
							<Input bind:ref={searchInput} bind:value={query} aria-label={searchLabel} placeholder={searchLabel} class="h-8 text-xs" />
						</div>
					{:else if tool === 'filter'}
						<div class="p-2">
							<MultiSelectEditor compactOnMobile size="sm" bind:value={selectedVendors} options={vendors.map((vendor) => ({ label: vendor.label, value: vendor.id, icon: vendor.icon }))} />
						</div>
					{/if}
					<div class="flex items-center justify-end gap-1 p-1.5">
						{@render toolButton({ label: searchLabel, icon: 'search', pressed: tool === 'search', onPress: () => toggleTool('search') })}
						{@render toolButton({ label: filterLabel, icon: 'filter', pressed: tool === 'filter', onPress: () => toggleTool('filter') })}
						{@render toolButton({ label: selectAllLabel, icon: 'check', disabled: !canSelectMatches, onPress: selectMatches })}
						{@render toolButton({ label: clearSelectionLabel, icon: 'x', disabled: !canClearMatches, onPress: clearMatches })}
					</div>
				</div>
			</div>
		</Popover.Content>
	</Popover.Portal>
</Popover.Root>
