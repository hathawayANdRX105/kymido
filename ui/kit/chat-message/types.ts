// 聊天消息的展示契约。
// 只描述组件渲染所需字段，不携带传输层或业务 DTO。

/** 工具种类的展示词汇：与 harness 线协议取值一致，但 kit 不依赖 $api，映射由页面在边界完成。 */
export type ChatToolKind = 'read' | 'search' | 'edit' | 'execute' | 'completion' | 'other'

export type ChatRole = 'user' | 'assistant'

/** 消息种类：渲染分发的稳定键。 */
export enum ChatMessageKind {
	User = 'user',
	Assistant = 'assistant',
}

/** 助手回复的生命周期状态。 */
export type ChatStatus = 'streaming' | 'done' | 'stopped' | 'error' | 'max_iters' | 'final_missing'

export type ChatToolStatus = 'running' | 'completed' | 'failed'

export interface ChatToolCall {
	id: string
	name: string
	kind: ChatToolKind
	/** 用户可读的短标题，通常是路径或第一个参数。 */
	title: string
	status: ChatToolStatus
	/** 输入文本（可能只是前几行预览；inputLines 是全文行数）。 */
	input?: string
	/** 输入全文总行数；缺省表示 input 已含全文。 */
	inputLines?: number
	output?: string
	/** 输出全文总行数；缺省表示 output 已含全文。 */
	outputLines?: number
}

/** 工具调用完整内容的异步取数结果（历史消息只带预览行）。 */
export interface ChatToolDetail {
	toolInput?: string
	toolOutput?: string
}

export type ChatToolDetailLoader = (toolCallId: string) => Promise<ChatToolDetail | null>

export interface ChatTextPart {
	id: string
	type: 'text'
	text: string
	attemptId?: number
}

export interface ChatFinalPart {
	id: string
	type: 'final'
	text: string
	attemptId?: number
}

export interface ChatReasoningPart {
	id: string
	type: 'reasoning'
	text: string
	attemptId?: number
}

export interface ChatToolPart {
	id: string
	type: 'tool'
	tool: ChatToolCall
}

/** 助手输出按事件顺序保留普通文本、最终报告、思考和工具。 */
export type ChatMessagePart = ChatTextPart | ChatFinalPart | ChatReasoningPart | ChatToolPart

/** 用户消息在分支点上的版本：同一父节点下同 kind 的兄弟。 */
export interface ChatVersion {
	index: number
	count: number
	prevSeq?: number | null
	nextSeq?: number | null
}

export interface ChatMessage {
	id: string
	role: ChatRole
	/** 用户输入原文；助手为供复制使用的 Markdown 正文串联。 */
	text: string
	parts: ChatMessagePart[]
	status: ChatStatus
	error?: string
	/** Harness 持久化的回合耗时（毫秒）；历史缺失时不显示。 */
	elapsedMs?: number
	/** 历史条目的存储位置；实时消息没有。 */
	seq?: number
	parentSeq?: number | null
	/** 用户消息在分支点上的版本。 */
	version?: ChatVersion
}

export function chatMessageKind(role: ChatRole): ChatMessageKind {
	return role === 'user' ? ChatMessageKind.User : ChatMessageKind.Assistant
}
