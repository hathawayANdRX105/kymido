<script lang="ts">
	import type { ButtonProps } from "$kit/button/index.js";
	import { Button } from "$kit/button/index.js";
	import { cn } from "$helper/utils.js";

	let {
		class: className,
		size = "md",
		ref = $bindable(null),
		children,
		...restProps
	}: Omit<ButtonProps, "href" | "size" | "variant"> & {
		size?: "sm" | "md";
	} = $props();
</script>

<Button
	bind:ref
	variant="ghost"
	size={size === "sm" ? "icon-xs" : "icon-sm"}
	class={cn("rounded-md p-0 [&_svg:not([class*=size-])]:size-4", className)}
	{...restProps}
>
	{@render children?.()}
</Button>
