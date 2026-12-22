# M6 审查（2026-12-22）

审查者：**AI 自检**；用户本人审查：待审查；Muse：待验收。

- [x] 契约文档与代码一致：`test_01` 校验新表/新列存在；`test_04` 校验新列 ISO8601 UTC、旧列 `raised_at` 为旧格式（例外已写入文档）；`test_03` 实际枚举 ⊆ 契约表。
- [x] CHECK 真生效：`test_02` 用直接 SQL 插非法 role/audience/channel/status 全部 IntegrityError，且 `UNIQUE(alert_id,audience)` 生效。
- [x] 幂等：`test_05` 用旧结构库（缺新表/新列 + 存量数据）连续迁移两次，第一次建 3 表补 10 列、存量行不变，第二次新增表/列均为空；`settings.schema_version=2`。
- [x] 备份/回滚：`test_06` 备份哈希等于源；插入新行后回滚，新行消失、旧行保留、回滚前自动另存 pre-rollback 备份且其中仍能找回被丢弃的写入。
- [x] 正式库副本演练（`evidence/M6/test-result.txt` 第 4 段）：22 表 → 25 表，alerts 22→22 行、users 6→6 行；第二次迁移「无」。
- [x] 回归：smoke 7 + safety 20 + schema 6 全过。
- 限制/诚实说明：时间格式未做到「全库 UTC」——旧表仍为东八区墙钟字符串，已作为契约例外与迁移计划写入文档，不谎称已统一。
- 修复记录：测试首跑因 Windows 下 SQLite 连接未关闭导致 `-wal` 占用（PermissionError），修的是 `migrate_db.py`（显式 close）而不是测试断言。
