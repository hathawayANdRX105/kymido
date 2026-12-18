<script lang="ts">
	// 404 兜底页 —— 一个薄封装：布局与文案兜底都在
	// ErrorPage 中；本文件只固定状态码。
	import ErrorPage, { type ErrorPageProps } from './error_page.svelte'

	let props: Omit<ErrorPageProps, 'status'> = $props()
</script>

<ErrorPage status="not_found" {...props} />
