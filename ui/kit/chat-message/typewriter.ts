// 打字机节奏：按积压量自适应速度，积压越多追赶越快；纯函数便于测试。
export interface TypewriterOptions {
	/** 无积压时的基础速度（字符/秒）。 */
	baseCharsPerSecond?: number
	/** 期望追上积压所需的秒数，决定积压时的加速上限。 */
	catchUpSeconds?: number
}

export interface TypewriterTick {
	revealed: number
	done: boolean
}

/** 推进一帧：永不回退，最多追到目标长度。 */
export function typewriterTick(
	revealed: number,
	target: number,
	elapsedMs: number,
	options: TypewriterOptions = {},
): TypewriterTick {
	const base = options.baseCharsPerSecond ?? 30
	const catchUp = options.catchUpSeconds ?? 6
	const rate = Math.max(base, (target - revealed) / catchUp)
	const advance = Math.max(1, Math.floor((rate * Math.max(0, elapsedMs)) / 1000))
	const next = Math.min(target, revealed + advance)
	return { revealed: next, done: next >= target }
}
