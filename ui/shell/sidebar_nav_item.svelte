<script lang="ts">
	import { Tween } from 'svelte/motion'
	import { cubicOut } from 'svelte/easing'
	import { onDestroy } from 'svelte'
	import * as Sidebar from '$kit/sidebar/index.js'
	import { NavigationIcon } from '$ui/icon/index.js'
	import { navItemLabel, type NavItem } from '$router/nav.js'

	let {
		item,
		index,
		active,
		onNavigate,
	}: {
		item: NavItem
		index: number
		active: boolean
		onNavigate: (id: string) => void
	} = $props()

	const reduceMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
	const entrance = new Tween(0, { duration: 420, easing: cubicOut })
	let started = false

	$effect(() => {
		if (started) return
		started = true
		const reduced = reduceMotionQuery.matches
		void entrance.set(1, { delay: reduced ? 0 : index * 55, duration: reduced ? 0 : 420 })
	})

	onDestroy(() => void entrance.set(entrance.current, { duration: 0 }))
</script>

<Sidebar.MenuItem
	style={`opacity: ${entrance.current}; transform: translateY(${(1 - entrance.current) * 8}px)`}
>
	<Sidebar.MenuButton
		class="h-[1.875rem]"
		isActive={active}
		tooltipContent={navItemLabel(item)}
		onclick={() => onNavigate(item.id)}
	>
		<NavigationIcon name={item.icon} size={16} />
		<span>{navItemLabel(item)}</span>
	</Sidebar.MenuButton>
</Sidebar.MenuItem>
