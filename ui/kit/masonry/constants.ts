/** `MasonryLayout`、`MasonryItem` 与 attach 模块共用的契约。 */

/** 标记 `MasonryLayout` 内 `MasonryItem` 包裹元素的属性。 */
export const ITEM_ATTRIBUTE = 'data-masonry-item'

/**
 * 以 px 为单位的行高 —— 由 `MasonryLayout` 渲染为 `grid-auto-rows`，
 * 并供 attach 模块的跨度计算使用；两者都以此值为准。
 */
export const ROW_UNIT = 1
