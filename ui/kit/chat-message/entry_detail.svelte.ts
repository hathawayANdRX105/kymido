// 历史条目的按需全文加载（reasoning / text 步骤共用）：展开时按 seq 取，失败可重试。
import type { ChatDetailLoader } from './types.js'

export class EntryDetail {
	loading = $state(false)
	failed = $state(false)
	full = $state<string | null>(null)
	private readonly seq: number | undefined
	private readonly loader: ChatDetailLoader | undefined

	constructor(seq: number | undefined, loader: ChatDetailLoader | undefined) {
		this.seq = seq
		this.loader = loader
	}

	async load(): Promise<void> {
		if (this.loading || this.seq == null || !this.loader) return
		this.loading = true
		this.failed = false
		try {
			const detail = await this.loader(this.seq)
			if (detail?.text != null) this.full = detail.text
			else this.failed = true
		} catch {
			this.failed = true
		} finally {
			this.loading = false
		}
	}
}
