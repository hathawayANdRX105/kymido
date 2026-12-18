<script lang="ts" module>
	export type ChipTone = 'neutral' | 'info' | 'success' | 'warning' | 'danger'
</script>

<script lang="ts">
	import { cn } from '$helper/utils.js'

	let {
		label,
		value = '',
		tone = 'neutral',
		dot = false,
		class: className,
	}: {
		label: string
		value?: string
		tone?: ChipTone
		dot?: boolean
		class?: string
	} = $props()

	const toneClass: Record<ChipTone, string> = {
		neutral: 'bg-secondary text-secondary-foreground',
		info: 'bg-[color:color-mix(in_oklab,var(--chart-1)_18%,transparent)] text-[color:var(--chart-1)]',
		success: 'bg-success/15 text-success',
		warning: 'bg-[color:color-mix(in_oklab,var(--chart-3)_18%,transparent)] text-[color:var(--chart-3)]',
		danger: 'bg-destructive/15 text-destructive',
	}
	const dotClass: Record<ChipTone, string> = {
		neutral: 'bg-muted-foreground',
		info: 'bg-[color:var(--chart-1)]',
		success: 'bg-success',
		warning: 'bg-[color:var(--chart-3)]',
		danger: 'bg-destructive',
	}
</script>

<span
	data-slot="chip"
	class={cn(
		'inline-flex min-w-0 shrink-0 items-center gap-1.5 rounded-md px-2 py-1 text-[0.65rem] font-medium leading-none whitespace-nowrap',
		toneClass[tone],
		className,
	)}
	role={dot ? 'status' : undefined}
>
	{#if dot}
		<span class={cn('size-1.5 shrink-0 rounded-full', dotClass[tone])} aria-hidden="true"></span>
	{/if}
	<span class="min-w-0 truncate">{label}</span>
	{#if value}
		<span class="shrink-0 font-mono tabular-nums">{value}</span>
	{/if}
</span>
