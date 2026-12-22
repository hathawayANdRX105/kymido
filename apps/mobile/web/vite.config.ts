import { svelte } from '@sveltejs/vite-plugin-svelte'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'
import { defineConfig } from 'vitest/config'

// ui 是纯源码层（无构建配置），入口通过 alias 引用；多入口
// （dev/apps）共用同一份主体源码。业务页面聚合在 ui/pages/ 下，
// 按 <domain>-<detail> 命名（单页域直接用域名），页面互相引用走相对路径，
// 不设 $page-* 别名。
const svelteRoot = path.resolve(import.meta.dirname, '../../../ui')
// 共享字体与静态资源放在 ui/assets：各 app 复用同一份。
const publicDir = path.resolve(svelteRoot, './assets')
const svelteShell = path.resolve(svelteRoot, './shell')

// https://vite.dev/config/
export default defineConfig({
	plugins: [svelte(), tailwindcss()],
	publicDir,
	resolve: {
		alias: [
			{ find: /^\$api$/, replacement: path.resolve(import.meta.dirname, './src/api.ts') },
			{ find: /^\$app-nav$/, replacement: path.resolve(import.meta.dirname, './src/nav.ts') },
			{ find: '$kit', replacement: path.resolve(svelteRoot, './kit') },
			{ find: '$theme', replacement: path.resolve(svelteRoot, './theme') },
			{ find: '$helper', replacement: path.resolve(svelteRoot, './helper') },
			{ find: '$i18n', replacement: path.resolve(svelteRoot, './i18n') },
			{ find: '$shell', replacement: path.resolve(svelteRoot, './shell') },
			{ find: '$router', replacement: path.resolve(svelteRoot, './router') },
			{ find: '$ui', replacement: svelteRoot },
		],
		// 出现第二份 Svelte 副本会破坏 runes 与 context 身份；只保留一份。
		dedupe: ['svelte'],
	},
	server: {
		// 允许任意 Host 访问（默认只认 localhost / IP，其他主机名会被 Vite 以 403 拦截）；
		// 监听地址仍由 --host 控制（mobile.sh 默认 127.0.0.1）。
		allowedHosts: true,
		// ui/ 在应用目录之外（../../.. 是仓库根），显式允许，避免 Vite 8 的 fs 限制把共享源码拒之门外。
		fs: {
			allow: [path.resolve(import.meta.dirname, '../../..')],
		},
		// 仅开发期：开发时前端壳与后端跑在不同端口；生产环境两者同源提供服务。
		// 后端是单进程：管理面、Harness 与内嵌 gateway 共用同一个监听端口。
		proxy: {
			'/api/harness': {
				target: process.env.VITE_API_TARGET ?? 'http://127.0.0.1:3000',
				changeOrigin: true,
			},
			'/api': {
				// 管理面（模型管理 + presets）：config/server.listen。
				// 仅开发期：可用 VITE_API_TARGET 覆盖，供随机端口的开发启动使用。
				target: process.env.VITE_API_TARGET ?? 'http://127.0.0.1:3000',
				changeOrigin: true,
			},
			// 内嵌网关（模型请求）：/v1、/v1/*、/v1beta*、/healthz。
			'/v1': {
				target: process.env.VITE_API_TARGET ?? 'http://127.0.0.1:3000',
				changeOrigin: true,
			},
			'/v1beta': {
				target: process.env.VITE_API_TARGET ?? 'http://127.0.0.1:3000',
				changeOrigin: true,
			},
			'/healthz': {
				target: process.env.VITE_API_TARGET ?? 'http://127.0.0.1:3000',
				changeOrigin: true,
			},
		},
		// 预转换壳入口链，避免首次导航为每个页面付一次 Svelte 冷编译。
		warmup: {
			clientFiles: [
				'./src/main.ts',
				path.join(import.meta.dirname, './src/nav.ts'),
				path.join(svelteShell, 'console_shell.svelte'),
				path.join(svelteRoot, 'router/router.svelte.ts'),
			],
		},
	},
	optimizeDeps: {
		// 这些由 ui 在首屏导入；预打包可避免初次扫描后必然发生的重载。
		include: ['bits-ui', 'cn', 'tailwind-variants'],
	},
	test: {
		environment: 'node',
		server: {
			deps: { inline: ['@runeglow/svelte'] },
		},
		// 单测归属共享模块：全部与实现同目录（ui 与各 app 的 src）。
		include: ['src/**/*_test.ts', '../../../ui/**/*_test.ts'],
	},
})
