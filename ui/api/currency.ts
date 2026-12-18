// 货币端点——定义列表与 upsert。USD 是固定的基准
// 货币（internal_rate = 1）；其他汇率必须为正且有限。

import { api, ApiError } from './client.js'
import { localValue, onMissingRoute } from './local_data.js'

/** 后端返回的标准列表信封。 */
export interface ItemsDto<T> {
	items: T[]
	total?: number
}

/** 货币定义。`kind` 是 "points"（余额货币）或 "fiat"（仅供定价展示）。 */
export interface CurrencyView {
	code: string
	name: string
	internal_rate: number
	enabled: boolean
	remark: string
	symbol: string
	kind: string
	precision: number
}

const localCurrencies = localValue<CurrencyView[]>('currencies', () => [
	{
		code: 'USD',
		name: '美元',
		internal_rate: 1,
		enabled: true,
		remark: '余额与定价基准',
		symbol: '$',
		kind: 'points',
		precision: 2,
	},
	{
		code: 'CNY',
		name: '人民币',
		internal_rate: 7.2,
		enabled: true,
		remark: '展示用货币',
		symbol: '¥',
		kind: 'fiat',
		precision: 2,
	},
])

export async function listCurrencies(): Promise<CurrencyView[]> {
	return onMissingRoute(
		api.get<ItemsDto<CurrencyView>>('/api/currency').then((page) => page.items ?? []),
		() => localCurrencies.get(),
	)
}

function checkedCurrency(body: CurrencyView): CurrencyView {
	const code = typeof body.code === 'string' ? body.code.trim().toUpperCase() : ''
	if (!/^[A-Z][A-Z0-9_]{0,15}$/.test(code)) {
		throw new ApiError('http', 'Currency code must be a nonempty currency or points code.', 422)
	}
	if (typeof body.name !== 'string' || !body.name.trim()) {
		throw new ApiError('http', 'Currency name is required.', 422)
	}
	if (
		typeof body.internal_rate !== 'number' ||
		!Number.isFinite(body.internal_rate) ||
		body.internal_rate <= 0
	) {
		throw new ApiError('http', 'Currency internal_rate must be positive and finite.', 422)
	}
	if (code === 'USD' && body.internal_rate !== 1) {
		throw new ApiError('http', 'USD is the base currency and its internal_rate must be 1.', 422)
	}
	if (typeof body.enabled !== 'boolean') {
		throw new ApiError('http', 'Currency enabled must be a JSON boolean.', 422)
	}
	if (body.kind !== 'points' && body.kind !== 'fiat') {
		throw new ApiError('http', 'Currency kind must be points or fiat.', 422)
	}
	if (!Number.isInteger(body.precision) || body.precision < 0 || body.precision > 8) {
		throw new ApiError('http', 'Currency precision must be an integer from 0 to 8.', 422)
	}
	return { ...body, code }
}

export async function upsertCurrency(body: CurrencyView): Promise<CurrencyView> {
	const checked = checkedCurrency(body)
	return onMissingRoute(
		api.post<{ currency: CurrencyView }>('/api/currency', checked).then((resp) => resp.currency),
		() => {
			const rows = localCurrencies.get()
			const index = rows.findIndex((row) => row.code === checked.code)
			if (index < 0) rows.unshift(checked)
			else rows[index] = checked
			localCurrencies.set(rows)
			return checked
		},
	)
}
