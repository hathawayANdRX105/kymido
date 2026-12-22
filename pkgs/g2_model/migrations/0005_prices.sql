-- 网关模型的基础价格：原始价为美元 / 百万 token（$/M），
-- 目录加载器用 PriceRow.fromDollars 换算成内部单位后再交给数据面。

-- model_prices：模型基础价格，单位为美元 / 百万 token。
CREATE TABLE IF NOT EXISTS model_prices (
    model TEXT PRIMARY KEY,
    input REAL NOT NULL,
    output REAL NOT NULL,
    cache REAL NOT NULL DEFAULT 0
);
