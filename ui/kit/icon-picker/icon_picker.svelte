<script lang="ts">
	import { Button } from '$kit/button/index.js'
	import { ICON_CATEGORIES, Icon, LlmIcon, NO_LOGO, filterIconCatalog, type IconCategory, type IconFilterCategory, type IconSelection, type LlmIconName } from '$ui/icon/index.js'
	import * as ToggleGroup from '$kit/toggle-group/index.js'
	import { Input } from '$kit/input/index.js'
	import {
		EditorBeam,
		editorFocusClass,
		editorHoverClass,
		editorReducedFocusClass,
		editorSelectedClass,
	} from '$kit/beam/index.js'
	import { MultiSelectEditor } from '$kit/form/index.js'
	import { cn } from '$helper/utils.js'
	import { t } from '$i18n/index.svelte.js'

	// 属性：受控的当前选择、选中回调、可选的固定分类。
	type Props = {
		value?: IconSelection | null
		/// 选中变化回调；调用方按 `selection.name` 落库稳定键。
		onselect?: (selection: IconSelection) => void
		category?: IconFilterCategory
		class?: string
	}

	// 受控属性解构：value 为 $bindable，父组件可双向绑定。
	let {
		value = $bindable<IconSelection | null>(null),
		onselect,
		category: fixedCategory,
		class: className,
	}: Props = $props()

	/// 受控选择：所有选中动作都写回 `value`（$bindable），因此父组件用
	/// `value={...}` 单向传值时显示也会跟随；用 `bind:value` 时双向同步。

	/// 「不设置图标」永远是第一项且默认选中：未给出选择时它就是当前值。
	const noLogoLabel = $derived(t('kit.icon_picker.none'))
	const current = $derived<IconSelection>(value ?? { category: 'llm', name: NO_LOGO })

	// 过滤状态与派生：搜索词、分类切换、过滤结果与选项列表。
	let query = $state('')
	let selectedCategory = $state<IconFilterCategory>('all')
	const filteredIcons = $derived(filterIconCatalog(query, fixedCategory ?? selectedCategory))
	const categories = $derived.by((): readonly IconFilterCategory[] =>
		fixedCategory ? [fixedCategory] : ['all', ...ICON_CATEGORIES],
	)
	const llmOptions = $derived.by(() => {
		const options = filteredIcons
			.filter((icon) => icon.category === 'llm')
			.map((icon) => ({
				label: icon.label,
				value: icon.name,
				icon: icon.name as LlmIconName,
			}))
		// 占位项不受搜索影响，始终排在第一。
		return [{ label: noLogoLabel, value: NO_LOGO, icon: NO_LOGO as LlmIconName }, ...options]
	})
	const selectedLlmNames = $derived(current.category === 'llm' ? [current.name] : [])

	// 动作：选中/取消回到占位项、分类文案、单选模式的选中更新。
	function chooseIcon(selection: IconSelection): void {
		// 点已选中的项不再取消到"无选择"，而是回到占位项：选择器永远有一个当前值。
		const same = current.category === selection.category && current.name === selection.name
		const next: IconSelection = same ? { category: 'llm', name: NO_LOGO } : selection
		value = next
		onselect?.(next)
	}

	function categoryLabel(item: IconCategory): string {
		return t(`kit.icon_picker.${item}`)
	}

	function updateLlmSelection(names: string[]): void {
		// 单选模式下清空等同于选回占位项。
		const name = (names[0] ?? NO_LOGO) as LlmIconName
		chooseIcon({ category: 'llm', name })
	}
</script>

<!-- 顶部过滤区：搜索框与分类切换（固定分类时隐藏分类行）。 -->
<div class={cn('space-y-3', className)}>
	<div class="space-y-2">
		<Input
			bind:value={query}
			placeholder={t('kit.icon_picker.search_placeholder')}
			aria-label={t('kit.icon_picker.search')}
			type="search"
		/>
		{#if !fixedCategory}
			<ToggleGroup.Root
				type="single"
				value={selectedCategory}
				onValueChange={(next) => (selectedCategory = (next || 'all') as IconFilterCategory)}
				variant="outline"
				size="sm"
				class="max-w-full flex-nowrap overflow-x-auto"
				aria-label={t('kit.icon_picker.categories')}
			>
				{#each categories as item (item)}
					<ToggleGroup.Item value={item} aria-label={item === 'all' ? t('kit.icon_picker.all') : categoryLabel(item)}>
						{item === 'all' ? t('kit.icon_picker.all') : categoryLabel(item)}
					</ToggleGroup.Item>
				{/each}
			</ToggleGroup.Root>
		{/if}
	</div>
<!-- llm 分类用 chip 多选编辑器，其余分类用图标网格。 -->
	{#if fixedCategory === 'llm'}
		<!-- 至少容纳 5 行 chip（5 x 2.5rem 行高 + 4 x gap-1.5）；超出按内容滚动，桌面与移动端同一规则。 -->
		<MultiSelectEditor
			class="min-h-56 gap-1.5 overflow-y-auto"
			options={llmOptions}
			value={selectedLlmNames}
			selectionMode="single"
			compactOnMobile
			onvaluechange={updateLlmSelection}
		/>
	{:else}
	<!-- 至少容纳 5 行图标（5 x 2rem 行高 + 4 x gap-0.5）；超出按内容滚动，桌面与移动端同一规则。 -->
	<div class="rounded-lg border p-1">
		<div class="grid min-h-42 auto-rows-[2rem] grid-cols-[repeat(auto-fill,minmax(2rem,1fr))] gap-0.5 overflow-y-auto" role="group" aria-label={t('kit.icon_picker.results')}>
			{#each filteredIcons as icon (icon.category + ':' + icon.name)}
				{@const selected = value?.category === icon.category && value.name === icon.name}
				<EditorBeam active={selected} class="size-8">
					<Button
						class={cn(
							'relative size-8 max-w-full p-0 focus-visible:ring-0 outline-none',
							editorHoverClass,
							editorFocusClass,
							editorReducedFocusClass,
							selected && cn(editorSelectedClass, 'z-10 rounded-none'),
						)}
						variant="ghost"
						aria-pressed={selected}
						aria-label={`${categoryLabel(icon.category)}: ${icon.label}`}
						title={icon.label}
						onclick={() => chooseIcon({ category: icon.category, name: icon.name } as IconSelection)}
					>
						{#if selected}
							<span class="text-muted-foreground pointer-events-none absolute -top-1.5 -start-1.5 inline-flex size-3 items-center justify-center font-mono text-xs font-medium leading-none" aria-hidden="true">+</span>
							<span class="text-muted-foreground pointer-events-none absolute -top-1.5 -end-1.5 inline-flex size-3 items-center justify-center font-mono text-xs font-medium leading-none" aria-hidden="true">+</span>
							<span class="text-muted-foreground pointer-events-none absolute -bottom-1.5 -start-1.5 inline-flex size-3 items-center justify-center font-mono text-xs font-medium leading-none" aria-hidden="true">+</span>
							<span class="text-muted-foreground pointer-events-none absolute -bottom-1.5 -end-1.5 inline-flex size-3 items-center justify-center font-mono text-xs font-medium leading-none" aria-hidden="true">+</span>
						{/if}
						{#if icon.category === 'llm'}
							<LlmIcon name={icon.name as LlmIconName} size={24} />
						{:else}
							<Icon name={icon.name} size={20} />
						{/if}
					</Button>
				</EditorBeam>
			{:else}
				<p class="col-span-full py-4 text-center text-sm text-muted-foreground">{t('kit.icon_picker.empty')}</p>
			{/each}
		</div>
	</div>
	{/if}

<!-- 结果数播报：仅供屏幕阅读器。 -->
	<p class="sr-only" aria-live="polite">{filteredIcons.length} {t('kit.icon_picker.matches')}</p>
</div>
