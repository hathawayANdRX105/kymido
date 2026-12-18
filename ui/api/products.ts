// 商品目录端点 — /api/products 列表、创建、更新与删除。
//
// 商品是货架上一件东西的唯一正本：类目 + Access + 限制行 + 价格行。
// GET /api/products 返回 PageDto<ProductView>（由 pagination.listPage 解析）。
// POST /api/products 创建，PUT /api/products/{key} 更新，DELETE 删除。
// 契约字段与后端 src/dto.zig 的 Product* 一一对应。

import { api } from './client.js'
import { listPage, type PageDto } from './pagination.js'

export type ProductCategory = 'model' | 'wallet' | 'forum' | 'harness'
export type ProductVisibility = 'public' | 'private'
export type ProductValidityKind = 'never' | 'duration' | 'absolute'
export type ProductLimitUnit = 'tokens' | 'requests' | 'count'
export type ProductLimitPeriod = 'lifetime' | 'daily' | 'monthly' | 'fixed_window'

export interface ProductAccessView {
	resource: string
}

export interface ProductLimitView {
	target: string
	unit: string
	limit_value: number
	period: string
	window_seconds?: number | null
}

export interface ProductPriceView {
	model_pattern: string
	currency_code: string
	input_per_m?: number | null
	output_per_m?: number | null
	cache_per_m?: number | null
	multiplier: number
}

export interface ProductView {
	key: string
	category: string
	name: string
	description: string
	priority: number
	auto_grant: boolean
	visibility: string
	status: number
	validity_kind: string
	validity_seconds: number | null
	expires_at: string | null
	credit_units: number
	access: ProductAccessView[]
	limits: ProductLimitView[]
	prices: ProductPriceView[]
	created_at: string
	updated_at: string
}

export interface ProductUpsertRequest {
	category: string
	name: string
	description?: string
	priority?: number
	auto_grant?: boolean
	visibility?: string
	status?: number
	validity_kind?: string
	validity_seconds?: number | null
	expires_at?: string | null
	credit_units?: number
	access?: ProductAccessView[]
	limits?: ProductLimitView[]
	prices?: ProductPriceView[]
}

export type ProductPage = PageDto<ProductView>

export function listProducts(page = 1, size = 20): Promise<ProductPage> {
	return listPage<ProductView>('/api/products', page, size)
}

export function createProduct(body: ProductUpsertRequest): Promise<ProductView> {
	return api.post<ProductView>('/api/products', body)
}

export function updateProduct(key: string, body: ProductUpsertRequest): Promise<ProductView> {
	return api.put<ProductView>(`/api/products/${encodeURIComponent(key)}`, body)
}

export function deleteProduct(key: string): Promise<unknown> {
	return api.delete(`/api/products/${encodeURIComponent(key)}`)
}
