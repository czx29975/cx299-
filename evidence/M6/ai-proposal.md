# M6 方案（AI 自拟，待人工复核）

- 契约文档按「命名 / 状态枚举表 / 时间格式 / 表清单 / 迁移规则 / 契约测试」组织；显式列出旧表时间为 `YYYY-MM-DD HH:MM:SS`（东八区墙钟）的例外，避免文档承诺与代码不符。
- `db.py` 增 `SCHEMA_VERSION="2"`，`db.init()` 末尾把 `schema_version` 写入 `settings`（幂等 upsert）。
- `scripts/migrate_db.py` 仅依赖标准库 + 复用 `db.SCHEMA / db.MIGRATIONS / db.SCHEMA_VERSION`：`migrate()` 建缺失表（executescript IF NOT EXISTS）+ 按 PRAGMA 补缺失列 + 设置版本；`backup()` 复制到库同目录 `backups/<name>-<tag>-<时间戳>.db`；`rollback()` 先 `pre-rollback` 备份当前库、清 `-wal/-shm`、再复制备份覆盖。
- 实现中发现的真实问题：`with sqlite3.Connection` 只提交不关闭，导致 Windows 下 `-wal` 被占用、回滚替换失败；已改为显式 `close()`（migrate/status），并在测试注释说明。`rollback` 在测试里也要求调用方先关闭连接。
- 测试 6 项（见 test_schema_contract.py），另在**正式库副本**上跑 CLI 迁移演练（原库不动）。
