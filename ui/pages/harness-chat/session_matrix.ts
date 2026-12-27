// 会话状态 + 当前流式阶段 → 统一的状态点阵。
// 会话树（session_option）与聊天室工作记录头行（assistant_message）共用这套映射：
// 同一个会话两处看到的是同一种点阵，不再两套。
import type { ChainPhase } from '$kit/chat-message/chain_phase.js'
import type { MatrixEffect } from '$kit/dot-matrix/index.js'
import type { HarnessSessionStatus } from '$api'

/**
 * 状态 → 点阵：
 *   running 有实时阶段（thinking/writing/coding/syncing）就用阶段；没有本地流（如页面重载）回落 syncing
 *   blocked → searching（雷达扫描）
 *   completed → done；failed / final_missing / max_iters → error
 *   idle / cancelled / archived → idle 静态微光
 */
export function sessionMatrixEffect(
	status: HarnessSessionStatus,
	phase: ChainPhase | null = null,
): MatrixEffect {
	switch (status) {
		case 'running':
			return phase ?? 'syncing'
		case 'blocked':
			return 'searching'
		case 'completed':
			return 'done'
		case 'failed':
		case 'final_missing':
		case 'max_iters':
			return 'error'
		default:
			return 'idle'
	}
}
