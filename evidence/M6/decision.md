# M6 决策归档

- 契约版本 `schema_version=2`；新表/新列时间统一 UTC ISO8601（`timefmt`），旧列时间作为显式例外保留，迁移计划登记在 `docs/SCHEMA_CONTRACT.md §3`。
- 迁移只做加法（建缺失表/索引、补缺失列），永不 DROP/改写旧数据；每次 migrate 前强制备份；rollback 前再备当前库。
- 操作迁移前先看 `scripts/migrate_db.py status`；对真实库执行 migrate 属于上线动作，本轮只在副本上演练（真实库尚未迁移，首次启动服务时 `db.init()` 会自动幂等补齐）。
