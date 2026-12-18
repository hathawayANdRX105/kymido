<script lang="ts">
	// 503 错误页——薄封装：布局与文案回退都在
	// ErrorPage 中；本文件只固定状态码。
	import ErrorPage, { type ErrorPageProps } from './error_page.svelte'

	let props: Omit<ErrorPageProps, 'status'> = $props()
</script>

<ErrorPage status="under_maintenance" {...props} />
