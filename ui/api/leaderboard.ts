// 排行榜端点 —— 来自用量账本的消耗排行。
//
// GET /api/log/top?by=model|user 返回时间窗内消耗最高的消费者；
// `limit` 由后端截断。此处的读取均为只读。

import { api } from './client.js'
import { itemsFromWire } from './kymido_compat.js'
import { usageTopRowFromWire, type UsageTopRowDto } from './usage.js'

/**
 * GET /api/log/top?by=model —— 时间窗内的模型用量排行。
 *
 * `by` 取 `model`（默认）或 `user`。`start`/`end` 为 RFC3339 UTC 边界；
 * 省略时后端使用其默认窗口。返回已拆包的
 * `items` 数组（空数组表示无数据，而非错误）。
 */
export async function listLeaderboard(
	by = 'model',
	limit = 20,
	start?: string,
	end?: string,
): Promise<UsageTopRowDto[]> {
	const window = [
		start ? `&start=${encodeURIComponent(start)}` : '',
		end ? `&end=${encodeURIComponent(end)}` : '',
	].join('')
	const raw = await api.get<unknown>(`/api/log/top?by=${by}&limit=${limit}${window}`)
	return itemsFromWire(raw).map(usageTopRowFromWire)
}
