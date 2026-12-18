// 论坛端点 —— 酒馆（Tavern）域的频道、帖子与评论。
//
// 线协议由共享契约固定：频道与帖子列表走统一分页信封（`listPage`），
// 写侧直接回显后端 DTO。页面只从这里取数，后端字段变化只触及本文件。

import { api } from './client.js'
import { listAllPages, listPage, type PageDto } from './pagination.js'

/** GET /api/forum/channels —— 一个论坛频道。 */
export interface ForumChannelDto {
	key: string
	name: string
	created_at: string
}

/** GET /api/forum/channels/{key}/posts —— 帖子摘要（列表项）。 */
export interface ForumPostSummaryDto {
	key: string
	channel_key: string
	title: string
	/** 作者展示名；账号已删除时为空串。 */
	author_name: string
	view_count: number
	reply_count: number
	created_at: string
}

/** GET /api/forum/posts/{key} —— 帖子正文（详情）。 */
export interface ForumPostDetailDto {
	key: string
	channel_key: string
	title: string
	body: string
	/** 作者展示名；账号已删除时为空串。 */
	author_name: string
	view_count: number
	reply_count: number
	created_at: string
}

/** GET /api/forum/posts/{key}/comments —— 一条评论。 */
export interface ForumCommentDto {
	key: string
	post_key: string
	body: string
	created_at: string
}

/** POST /api/forum/channels —— 新建频道（管理员）。 */
export interface ForumChannelCreateRequest {
	name: string
}

/** POST /api/forum/channels/{key}/posts —— 新建帖子。 */
export interface ForumPostCreateRequest {
	title: string
	body: string
}

/** POST /api/forum/posts/{key}/comments —— 新建评论。 */
export interface ForumCommentCreateRequest {
	body: string
}

function segment(value: string): string {
	return encodeURIComponent(value)
}

/** 论坛读取的请求上限：后端不可达时不能让页面永远停在骨架屏。 */
const FORUM_REQUEST_TIMEOUT_MS = 15_000

/** GET /api/forum/channels（自动翻页）—— 全部频道，供导航装配使用。 */
export function listAllForumChannels(): Promise<ForumChannelDto[]> {
	return listAllPages<ForumChannelDto>('/api/forum/channels', {
		signal: AbortSignal.timeout(FORUM_REQUEST_TIMEOUT_MS),
	})
}

/** POST /api/forum/channels —— 新建频道（管理员）。 */
export function createForumChannel(body: ForumChannelCreateRequest): Promise<ForumChannelDto> {
	return api.post<ForumChannelDto>('/api/forum/channels', body)
}

/** GET /api/forum/channels/{key}/posts?page=&size= —— 帖子的服务端分页。 */
export function listForumPosts(
	channelKey: string,
	page = 1,
	size = 20,
): Promise<PageDto<ForumPostSummaryDto>> {
	return listPage<ForumPostSummaryDto>(
		`/api/forum/channels/${segment(channelKey)}/posts`,
		page,
		size,
		AbortSignal.timeout(FORUM_REQUEST_TIMEOUT_MS),
	)
}

/** POST /api/forum/channels/{key}/posts —— 新建帖子。 */
export function createForumPost(
	channelKey: string,
	body: ForumPostCreateRequest,
): Promise<ForumPostDetailDto> {
	return api.post<ForumPostDetailDto>(`/api/forum/channels/${segment(channelKey)}/posts`, body)
}

/** GET /api/forum/posts/{key} —— 帖子详情。 */
export function getForumPost(postKey: string): Promise<ForumPostDetailDto> {
	return api.get<ForumPostDetailDto>(
		`/api/forum/posts/${segment(postKey)}`,
		AbortSignal.timeout(FORUM_REQUEST_TIMEOUT_MS),
	)
}

/** GET /api/forum/posts/{key}/comments?page=&size= —— 评论的服务端分页。 */
export function listForumComments(
	postKey: string,
	page = 1,
	size = 20,
): Promise<PageDto<ForumCommentDto>> {
	return listPage<ForumCommentDto>(
		`/api/forum/posts/${segment(postKey)}/comments`,
		page,
		size,
		AbortSignal.timeout(FORUM_REQUEST_TIMEOUT_MS),
	)
}

/** POST /api/forum/posts/{key}/comments —— 新建评论。 */
export function createForumComment(
	postKey: string,
	body: ForumCommentCreateRequest,
): Promise<ForumCommentDto> {
	return api.post<ForumCommentDto>(`/api/forum/posts/${segment(postKey)}/comments`, body)
}
