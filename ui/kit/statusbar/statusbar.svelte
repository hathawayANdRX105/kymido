<script lang="ts" module>
	export type StatusbarProps = {
		class?: string
		children?: import('svelte').Snippet
	}
</script>

<script lang="ts">
	// `Statusbar` —— 页面底部的状态条（shell 的成员，放在 kit 中以便
	// 每个产品界面都能复用它）。
	//
	// 放置契约：渲染在内容区（SidebarInset）内，紧贴
	// 视口边缘（无下外边距/内边距），因此始终位于侧边栏
	// 右侧，从不越过它。
	// 形状：高 32px（2rem）；内容右对齐，并通过一条
	// 顶部分隔线与页面分开。
	import { cn } from '$helper/utils.js'

	let { class: className, children }: StatusbarProps = $props()
</script>

<footer
	data-slot="statusbar"
	class={cn(
		'flex h-[2rem] shrink-0 items-center justify-end gap-2 border-t border-border bg-background px-2 text-xs text-muted-foreground',
		className,
	)}
>
	{@render children?.()}
</footer>
