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
	/** 输入全文长度（字符）。 */
	inputChars?: number
	output?: string
	/** 输出全文总行数；缺省表示 output 已含全文。 */
	outputLines?: number
	/** 输出全文长度（字符）。 */
	outputChars?: number
	/** 历史条目 seq；展开取全文时用（实时流没有）。 */
	seq?: number
}

/** 历史条目全文（按 seq 取）：文本条目给 text，工具条目给输入/输出。 */
export interface ChatEntryDetail {
	kind?: string
	text?: string
	toolInput?: string
	toolOutput?: string
}

/** 展开被截断的历史内容时，按条目 seq 向后端取全文。 */
export type ChatDetailLoader = (seq: number) => Promise<ChatEntryDetail | null>

export interface ChatTextPart {
	id: string
	type: 'text'
	text: string
	attemptId?: number
	/** 历史条目 seq；text 为预览时展开再取全文。 */
	seq?: number
	/** text 只是首行预览（完整内容需按 seq 取）。 */
	preview?: boolean
	/** 全文长度（字符）。 */
	chars?: number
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
	/** 历史条目 seq；text 为预览时展开再取全文。 */
	seq?: number
	/** text 只是首行预览（完整内容需按 seq 取）。 */
	preview?: boolean
	/** 全文长度（字符）。 */
	chars?: number
	/** 全文的 token 估算（历史预览时由后端给出，摘要行显示用）。 */
	tokens?: number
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
