// 活动指示的类型：图标层自有的词汇，不依赖任何业务模块。
// 业务侧（chat-message）用别名引用，避免业务类型反向渗进图标层。
export type ActivityKind = 'searching' | 'writing' | 'coding'
