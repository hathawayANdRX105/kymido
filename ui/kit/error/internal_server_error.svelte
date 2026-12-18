<script lang="ts">
	// 500 错误页 —— 一层薄封装：布局与文案回退都在
	// ErrorPage 中；本文件只固定状态码。
	import ErrorPage, { type ErrorPageProps } from './error_page.svelte'

	let props: Omit<ErrorPageProps, 'status'> = $props()
</script>

<ErrorPage status="internal_server_error" {...props} />
