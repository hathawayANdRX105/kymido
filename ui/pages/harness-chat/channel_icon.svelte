<script lang="ts">
	// 渠道图标：统一交给 icon 家的 LlmIcon（模型标记优先，其次 LLM 字形）。
	// 外框与选中态由使用方提供。
	import { LlmIcon } from '$ui/icon/index.js'
	import type { ChannelIconPreset } from './channel_icons.js'

	let { preset, class: className = '' }: { preset: ChannelIconPreset; class?: string } = $props()
</script>

<LlmIcon name={preset.icon} size={16} class={className} />
