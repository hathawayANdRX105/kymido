// 开发入口的 API 注册表。
//
// `$api` 由 Vite/TS 指向本文件；页面从这里拿到端点适配层。
// 共享实现仍在 `ui/api`，开发入口只导出当前页面与测试实际使用的域。
// 每个域显式列出，避免 `export *` 的命名遮蔽；没人引用的转出口
// 随手删除（共享层内部仍在使用的函数不受影响）。

export {
	errorMessage,
	onSessionCleared,
	readAccessToken,
	storeSessionTokens,
} from '$ui/api/client.js'

export {
	getApiRequestSequence,
	waitForApiIdle,
} from '$ui/api/activity.js'

export { PAGE_SIZE_DEFAULT } from '$ui/api/pagination.js'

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
	channelModelConfig,
	channelModelUpstream,
	listChannels,
	createChannel,
	updateChannel,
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
	listProbePromptPresets,
} from '$ui/api/presets.js'

export type {
	PresetDto,
	PresetFormat,
	PresetCreateRequest,
	PresetUpdateRequest,
	HeaderPresetDto,
	ProbePromptPresetDto,
} from '$ui/api/presets.js'

export {
	getChannelMonitor,
	probeChannelMonitor,
	probeChannelMonitorDraft,
} from '$ui/api/monitor.js'

export type {
	MonitorHistoryDto,
	ChannelMonitorDto,
	MonitorProbeResultDto,
	MonitorProbeDraftRequest,
} from '$ui/api/monitor.js'

export {
	listTopUsers,
	listUsageTrend,
	listChannelStats,
} from '$ui/api/usage.js'

export type {
	UsageTrendRowDto,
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
	harnessEntryDetail,
	harnessMarkRead,
	harnessCheckoutSession,
	harnessRewindSession,
	harnessForkSession,
	harnessCancelSession,
	harnessDirs,
	harnessRecentDirs,
	harnessRememberRecentDir,
	harnessForgetRecentDir,
	HarnessTransport,
} from '$ui/api/harness.js'

export type {
	ChatStreamEvent,
	ChatTransport,
	HarnessSessionStatus,
	HarnessSessionSummary,
	HarnessDirEntry,
	HarnessHistoryMessage,
	HarnessEntryDetail,
	ThinkingLevel,
	HarnessModelView,
	HarnessChannelView,
	HarnessSelection,
} from '$ui/api/harness.js'
