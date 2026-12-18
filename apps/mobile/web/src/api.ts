// 开发入口的 API 注册表。
//
// `$api` 由 Vite/TS 指向本文件；页面从这里拿到端点适配层。
// 共享实现仍在 `ui/api`，开发入口只导出当前页面实际使用的域。
// 每个域显式列出，避免 `export *` 的命名遮蔽。

export {
	api,
	ApiError,
	bindSessionRequests,
	clearSession,
	errorMessage,
	onSessionCleared,
	invalidateSessionRequests,
	readAccessToken,
	readCredentialCheckpoint,
	readRefreshToken,
	readSessionCheckpoint,
	storeSessionTokens,
} from '$ui/api/client.js'
export type { SessionClearReason, SessionPersistence } from '$ui/api/client.js'

export {
	getActiveApiRequestCount,
	getApiRequestSequence,
	waitForApiIdle,
} from '$ui/api/activity.js'

export { PAGE_SIZE_DEFAULT } from '$ui/api/pagination.js'

export { isAdminRole } from '$ui/api/auth.js'

export { fetchSelf, fetchSettings, updateSettings } from '$ui/api/settings.js'
export type { UserDto, UpdateSelfRequest, SettingsJson } from '$ui/api/settings.js'

export { listAliases, createAlias, deleteAlias, updateAlias } from '$ui/api/aliases.js'

export type {
	ModelAliasDto,
	AliasUpdateRequest,
	AliasCreateRequest,
	AliasRouting,
	AliasRoute,
	AliasRouteTier,
	AliasLayerStrategy,
	AliasRouteSelector,
} from '$ui/api/aliases.js'

export {
	channelModelAlias,
	channelModelUpstream,
	listChannels,
	createChannel,
	updateChannel,
	deleteChannel,
	fetchChannelModels,
} from '$ui/api/channels.js'

export type {
	ChannelModel,
	ChannelDto,
	ChannelCreateRequest,
	ChannelUpdateRequest,
	FetchChannelModelsRequest,
} from '$ui/api/channels.js'

export {
	listPresets,
	createPreset,
	updatePreset,
	deletePreset,
	listHeaderPresets,
	createHeaderPreset,
} from '$ui/api/presets.js'

export type {
	PresetDto,
	PresetFormat,
	PresetCreateRequest,
	PresetUpdateRequest,
	HeaderPresetDto,
} from '$ui/api/presets.js'

export { listMonitorAvailability, getChannelMonitor, probeChannelMonitor } from '$ui/api/monitor.js'

export type {
	MonitorAvailabilityDto,
	MonitorHistoryDto,
	ChannelMonitorDto,
	MonitorProbeResultDto,
} from '$ui/api/monitor.js'

export {
	usageTopRowFromWire,
	listTopUsers,
	listUsageTrend,
	getSelfStat,
	listSelfLogs,
	listChannelStats,
} from '$ui/api/usage.js'

export type {
	UsageTrendRowDto,
	UsageTopRowDto,
	UsageLogDto,
	UsageStatDto,
	ChannelStatDto,
} from '$ui/api/usage.js'

export {
	harnessStatus,
	harnessSessions,
	harnessCreateSession,
	harnessRenameSession,
	harnessArchiveSession,
	harnessUnarchiveSession,
	harnessPinSession,
	harnessUnpinSession,
	harnessDeleteSession,
	harnessHistory,
	harnessMarkRead,
	harnessCancelSession,
	harnessDirs,
	harnessModels,
	harnessSaveModel,
	harnessSelectModel,
	harnessSaveChannel,
	HarnessTransport,
} from '$ui/api/harness.js'

export type {
	ChatToolKind,
	ChatStreamEvent,
	ChatStopReason,
	ChatTransport,
	HarnessStatus,
	HarnessSession,
	HarnessSessionStatus,
	HarnessSessionSummary,
	HarnessDirEntry,
	HarnessDirListing,
	HarnessHistoryMessage,
	ThinkingLevel,
	HarnessModelView,
	HarnessChannelView,
	HarnessSelection,
	HarnessModels,
	HarnessModelSaveRequest,
	HarnessModelSelectRequest,
	HarnessChannelSaveRequest,
} from '$ui/api/harness.js'
