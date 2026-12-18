// 令牌端点——用户的 API 密钥（列表/创建/更新/删除/轮换）。

import { api, ApiError } from "./client.js";
import {
  tokenFromWire,
  tokenRequestToWire,
  type Wire,
} from "./kymido_compat.js";

/** GET 信封——Zig 列表端点返回 `{"items": [...], "total": n}`。 */
export interface ItemsDto<T> {
  items: T[];
  total?: number;
}

/** GET /api/token——单个用户密钥。`key` 是 UUID 定位符，`key_preview` 是掩码后的展示值。 */
export interface TokenDto {
  key: string;
  user_key: string;
  name: string;
  key_preview: string;
  quota: number;
  unlimited_quota: boolean;
  used_quota: number;
  expires_at: string | null;
  status: number;
  created_at: string;
}

export interface TokenCreateResult {
  plaintext: string;
  token: TokenDto;
}

/** POST /api/token/{key}/key——Zig 返回新的明文与轮换后的令牌。 */
export interface TokenRegenerateResult {
  plaintext: string;
  token: TokenDto;
}

export interface TokenCreateRequest {
  name: string;
  quota?: number;
  unlimited_quota?: boolean;
  expires_at?: string | null;
  status?: number;
}

export interface TokenUpdateRequest {
  name?: string;
  quota?: number;
  unlimited_quota?: boolean;
  expires_at?: string | null;
  status?: number;
}

function isRecord(value: unknown): value is Wire {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function tokenItems(raw: unknown): Wire[] {
  const items = Array.isArray(raw)
    ? raw
    : isRecord(raw)
      ? raw.items
      : undefined;
  if (!Array.isArray(items) || items.some((item) => !isRecord(item))) {
    throw new ApiError("decode", "Token list response is malformed.");
  }
  return items;
}

export async function listTokens(): Promise<TokenDto[]> {
  const raw = await api.get<unknown>("/api/token");
  return tokenItems(raw).map(tokenFromWire);
}

export async function createToken(
  body: TokenCreateRequest,
): Promise<TokenCreateResult> {
  const wire = tokenRequestToWire(body);
  const result = await api.post<unknown>("/api/token", wire);
  if (
    !isRecord(result) ||
    typeof result.plaintext !== "string" ||
    !result.plaintext ||
    !isRecord(result.token)
  ) {
    throw new ApiError(
      "decode",
      "Token creation response is missing its one-time plaintext or token.",
    );
  }
  return {
    plaintext: result.plaintext,
    token: tokenFromWire(result.token),
  };
}

export async function updateToken(
  key: string,
  body: TokenUpdateRequest,
): Promise<TokenDto> {
  const wire = tokenRequestToWire(body);
  const raw = await api.put<unknown>(`/api/token/${key}`, wire);
  if (!isRecord(raw))
    throw new ApiError("decode", "Token update response is malformed.");
  return tokenFromWire(raw);
}

export function deleteToken(key: string): Promise<unknown> {
  return api.delete(`/api/token/${key}`);
}

export async function regenerateToken(
  key: string,
): Promise<TokenRegenerateResult> {
  const result = await api.post<unknown>(`/api/token/${key}/key`);
  if (
    !isRecord(result) ||
    typeof result.plaintext !== "string" ||
    !result.plaintext ||
    !isRecord(result.token)
  ) {
    throw new ApiError(
      "decode",
      "Token rotation response is missing its new plaintext or token.",
    );
  }
  return {
    plaintext: result.plaintext,
    token: tokenFromWire(result.token),
  };
}
