// UI 状态 → 思考动画的映射表。换动画只改这里。
import type { OrbState } from 'runeglow/thinking-orbs'

/** 聊天界面里需要动画的活动阶段。 */
export type OrbPhase =
	| 'thinking' // 等待模型首个输出
	| 'reasoning' // 思考文本流式中
	| 'tool' // 工具执行中
	| 'writing' // 正文流式中
	| 'done' // 回复完成
	| 'stopped' // 用户中止
	| 'error' // 失败
	| 'idle' // 空闲 / 归档

/** 每个阶段对应的 runeglow 动画；改这里即可换动画。 */
export const ORB_PHASE_STATE: Record<OrbPhase, OrbState> = {
	thinking: 'working',
	reasoning: 'solving',
	tool: 'connecting',
	writing: 'weaving',
	done: 'breathing',
	stopped: 'breathing',
	error: 'searching',
	idle: 'breathing',
}
