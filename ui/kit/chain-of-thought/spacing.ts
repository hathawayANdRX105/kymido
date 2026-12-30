// 思考链的行距与行高，集中一处，避免各组件各写一个数字。
// 列表只有一列图标一条竖线：行距变了，导轨仍在行内穿过这段距离，线不断。
// 行距只加在行底（行通过继承的 --chain-row-gap 读取），相邻两行紧挨，线才接得上。

/** 行的内容行高（px）：图标与文字都按这条线垂直居中。 */
export const ROW_LINE = 20

/** 同一个 focus 内的条目之间、focus 与它展开内容之间的间距（px）。 */
export const ENTRY_GAP = 8

/** 顶层节点（goal、各 focus 组）之间、头部那一行到列表首节点的间距（px）。 */
export const GROUP_GAP = 16
