-- 网关模型的基础价格。
-- 数值已是每百万 token 的内部单位。

-- model_prices：模型基础价格，单位为每百万 token 的内部单位。
CREATE TABLE IF NOT EXISTS model_prices (
    model TEXT PRIMARY KEY,
    input REAL NOT NULL,
    output REAL NOT NULL,
    cache REAL NOT NULL DEFAULT 0
);
