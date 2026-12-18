<script lang="ts">
	// 可搜索标签的统一外观：前置状态点加文字。交互与过滤留给调用方，
	// 这里只消费已本地化的标签与语义色调，不读取任何业务 DTO。
	import { StatusDot } from '$kit/status-dot/index.js'
	import { cn } from '$helper/utils.js'

	let {
		label,
		title = label,
		class: className,
		dotClass = 'bg-muted-foreground',
		dotStyle,
	}: {
		label: string
		/** 悬停说明；默认就是标签本身。 */
		title?: string
		class?: string
		/** 状态点颜色；调用方按标签类别传主题令牌类。 */
		dotClass?: string
		/** 状态点的补充样式。 */
		dotStyle?: string
	} = $props()
</script>

<span
	data-slot="tag"
	class={cn(
		'inline-flex min-w-0 items-center gap-1.5 rounded-md border px-2 py-0.5 text-[0.6875rem] leading-5 whitespace-nowrap',
		className,
	)}
	{title}
>
	<StatusDot state="off" class={cn('size-1.5', dotClass)} label={label} style={dotStyle} />
	<span class="min-w-0 truncate">{label}</span>
</span>
