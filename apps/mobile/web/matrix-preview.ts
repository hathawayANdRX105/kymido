// 点阵四态预览入口（仅本地开发用）。
import { mount } from 'svelte'
import '$theme/tokens.css'
import { initLocale } from '$i18n/index.svelte.js'
import { initTheme } from '$theme/index.svelte.js'
import MatrixPreview from './matrix-preview.svelte'

initLocale()
initTheme()
mount(MatrixPreview, { target: document.getElementById('app')! })
