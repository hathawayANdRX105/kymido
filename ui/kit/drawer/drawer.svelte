<script lang="ts">
	// Drawer 根：仅持有 open 状态与 Dialog 语义（焦点锁、ESC、滚动锁）。
	// 与 `$kit/sheet` 无关：抽屉的外观、头部与动效都在本套件里。
	import { Dialog as DrawerPrimitive } from 'bits-ui'

	let { open = $bindable(false), ...restProps }: DrawerPrimitive.RootProps = $props()
</script>

<DrawerPrimitive.Root bind:open {...restProps} />
