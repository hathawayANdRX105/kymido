// 点阵 / 双行 header 预览入口（仅本地开发用，不进构建产物校验）。
import { mount } from 'svelte'
import '$theme/tokens.css'
import { initLocale } from '$i18n/index.svelte.js'
import { initTheme } from '$theme/index.svelte.js'
import Preview from './thinking-preview.svelte'

initLocale()
initTheme()
mount(Preview, { target: document.getElementById('app')! })
