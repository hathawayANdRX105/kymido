-- 最近使用的目录：一行一条，按最近使用时间倒序读取。
-- 路径与 sessions.cwd 同为字符串原样保存（显示与树展开都按原路径匹配）。
CREATE TABLE IF NOT EXISTS recent_dirs (
    path       TEXT PRIMARY KEY,
    used_at    INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
