// 监控端点 —— 渠道探针可用率与探针历史。

import { api } from './client.js'

/** 后端返回的标准列表信封。 */
export interface ItemsDto<T> {
	items: T[]
	total?: number
}

/** GET /api/monitor?days=N —— 每渠道的探针可用率。 */
export interface MonitorAvailabilityDto {
	channel_key: string
	days: number
	total: number
	ok_count: number
	availability: number | null
	avg_latency_ms: number | null
}

/** GET /api/monitor/{key} —— 一条探针历史记录。 */
export interface MonitorHistoryDto {
	id: number
	channel_key: string
	channel_name: string
	model: string
	ok: boolean
	status_code: number | null
	latency_ms: number
	error_kind: string
	message: string
	mode: string
	first_token_ms: number | null
	created_at: string
}

export interface ChannelMonitorDto {
	history: MonitorHistoryDto[]
	availability: MonitorAvailabilityDto
}

export async function listMonitorAvailability(days = 90): Promise<MonitorAvailabilityDto[]> {
	const page = await api.get<ItemsDto<MonitorAvailabilityDto>>(`/api/monitor?days=${days}`)
	return page.items ?? []
}

/** GET /api/monitor/{key} —— 单个渠道的探针可用率 + 近期历史。 */
export function getChannelMonitor(
	key: string,
	days = 30,
	limit = 30,
): Promise<ChannelMonitorDto> {
	return api.get<ChannelMonitorDto>(`/api/monitor/${key}?days=${days}&limit=${limit}`)
}

export interface MonitorProbeResultDto {
  ok: boolean;
  status: string;
  status_code: number;
  latency_ms: number;
  model: string;
  error_msg: string;
  /** 模型回复文本（2xx 时从响应体提取；失败为空）。 */
  reply?: string;
}

/** POST /api/monitor/{key} —— 触发一次上游测活探针；prompt 为本轮测活提示词（预设）。 */
export function probeChannelMonitor(
  key: string,
  model?: string,
  prompt?: string,
): Promise<MonitorProbeResultDto> {
  return api.post<MonitorProbeResultDto>(
    `/api/monitor/${key}`,
    { ...(model ? { model } : {}), ...(prompt ? { prompt } : {}) },
  );
}

/** POST /api/monitor/probe 的请求体：尚未保存的渠道用表单当前值探活。 */
export interface MonitorProbeDraftRequest {
  channel_type?: string;
  base_url: string;
  api_key?: string;
  model?: string;
  prompt?: string;
  settings?: unknown;
}

/** POST /api/monitor/probe —— 用表单当前值探活一次（不写渠道历史）。 */
export function probeChannelMonitorDraft(
  body: MonitorProbeDraftRequest,
): Promise<MonitorProbeResultDto> {
  return api.post<MonitorProbeResultDto>('/api/monitor/probe', body);
}
