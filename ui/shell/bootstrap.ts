// 控制台引导：初始化主题与语言，处理开发期种子账号，再挂载共享外壳。
import { mount } from 'svelte'
import '$theme/tokens.css'
import { initLocale } from '$i18n/index.svelte.js'
import { initTheme } from '$theme/index.svelte.js'
import ConsoleApp from '$shell/console_app.svelte'
import { ensureDevSession } from './dev_session.js'

/** 初始化共享主题与语言，处理开发会话，然后挂载控制台。 */
export async function bootstrapConsole(target: HTMLElement): Promise<void> {
	initLocale()
	initTheme()

	const devOffline = await ensureDevSession()
	mount(ConsoleApp, { target, props: { devOffline } })
}
