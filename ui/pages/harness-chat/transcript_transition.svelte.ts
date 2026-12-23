// 对话区切换过渡：先透明淡出并等待淡出完成，异步加载与重渲染在隐藏状态中完成，
// 最后等 DOM 提交并绘制一帧后淡入。分支版本切换与侧边栏 fork 共用同一个实例。
import { tick } from 'svelte'

/** 淡出等待时长（毫秒），与 chat_transcript.svelte 的 duration-100 对齐并留一点余量。 */
export const TRANSCRIPT_FADE_MS = 110

export interface TranscriptTransitionOptions {
	/** 是否等待淡出过渡结束；已缓存的内容可以跳过等待，加快出现。 */
	wait?: boolean
	/** 隐藏期间是否在内容区显示加载转圈（只在首次需要从后端加载时）。 */
	loading?: boolean
}

function wait(ms: number): Promise<void> {
	return new Promise((resolve) => setTimeout(resolve, ms))
}

function nextFrame(): Promise<void> {
	if (typeof requestAnimationFrame === 'undefined') return Promise.resolve()
	return new Promise((resolve) => requestAnimationFrame(() => resolve()))
}

export class TranscriptTransition {
	hidden = $state(false)
	/** 隐藏期间是否显示加载转圈。 */
	loading = $state(false)
	private generation = 0

	/**
	 * 立即透明隐藏；首次隐藏且需要等待时等淡出过渡结束再返回，
	 * 已隐藏或 `wait: false` 时直接返回。
	 */
	async hide(options: TranscriptTransitionOptions = {}): Promise<void> {
		const { wait: waitForFade = true, loading = false } = options
		this.generation += 1
		this.loading = loading
		if (this.hidden) return
		this.hidden = true
		if (waitForFade) await wait(TRANSCRIPT_FADE_MS)
	}

	/** 等 DOM 更新并绘制一帧后恢复可见并关闭加载态；被更新的过渡取代时不抢回显示。 */
	async reveal(): Promise<void> {
		const generation = ++this.generation
		await tick()
		await nextFrame()
		if (generation !== this.generation) return
		this.hidden = false
		this.loading = false
	}
}

/** 页面共享实例：侧边栏 fork 与聊天页版本切换共用同一个过渡状态。 */
export const transcriptTransition = new TranscriptTransition()
