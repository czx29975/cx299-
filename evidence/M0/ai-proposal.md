# M0 AI 方案（AI 自拟，待人工复核）

- 盘点只读命令：`git log/status`、`sqlite_master` 列表、`python scripts/sync_cloud.py`（预览模式）、`python tests/test_smoke.py`。
- 启动验证不碰正式库：`scripts/verify_baseline.py` 通过 `ANYU_DB_PATH` 指向临时目录，子进程启动 `app/server.py`（随机/独立端口），走真实 HTTP：`/api/setup` → 三端 `/api/auth/login` → `/api/sos` → 家属 `/api/alerts/{id}` → 直接查临时库计数；结束后终止子进程并删除临时目录。
- 文档产物：`docs/acceptance-contract.md`（验收口径、固定命令）、`docs/environment-baseline.md`（真实实测值）。
- 风险：正式库备份命名需带日期且不覆盖旧备份；`verify_baseline.py` 首次运行时误把 cookie 当 body 参数传导致 401，已修正为关键字参数后复跑通过（保留在 test-result 中说明，不隐瞒）。
