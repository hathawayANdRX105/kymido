<script lang="ts">
	// 403 错误页 — 薄包装：布局与文案回退都在
	// ErrorPage 中；本文件只固定状态码。
	import ErrorPage, { type ErrorPageProps } from './error_page.svelte'

	let props: Omit<ErrorPageProps, 'status'> = $props()
</script>

<ErrorPage status="forbidden" {...props} />
