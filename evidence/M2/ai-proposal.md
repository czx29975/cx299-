# M2 方案（AI 自拟，待人工复核）

- 比较方案 A（同事务落库）与 B（先建单 + 异步补偿），选 A，理由见 `docs/engineering-decision.md`（B 在 SQLite 单机场景下只省毫秒，却引入崩溃窗口与补偿扫描复杂度）。
- 新增 `app/notify_tasks.py`：`capability()` 实时判断通道；`insert_tasks()` 由调用方传入事务连接；`process_due()` 处理到期 pending；`kick()` 异步尽快处理但不阻塞请求；`summary()` 只报告任务状态。
- 数据库 `notify_tasks`：`audience/channel/status` 全带 CHECK 约束；`dedupe_key` 唯一索引；`attempts/max_attempts/last_error/next_attempt_at/delivered_at`。
- `service.create_sos()`：`BEGIN IMMEDIATE` 事务内做「查活跃 SOS → 去重或建单+事件+任务」，提交后返回 `{alert_id, deduplicated, tasks_created}`；`create_alert(level='sos')` 兼容旧调用，委托给它。
- 旧 `notify.send_async/sms_alert_async` 在 SOS 建单路径上移除，改由任务表驱动，避免双发；`ai.perform_action(sos)` 走 `create_sos` 并 `kick`，语音回复按真实状态措辞（不再说「我这就叫人来」）。
- 时间戳新表统一 UTC ISO8601（`app/timefmt.py`），旧表不动（M6 统一说明）。
- 测试（`tests/test_safety.py`，6 项）：任务落库与状态、去重、失败重试耗尽、故障注入事务回滚、重启恢复、家属/社区独立 + 唯一键约束；另跑原 7 项冒烟防回归。测试中短信失败用真实死端口 HTTP 请求触发，不用 mock 冒充送达；仅事务回滚用 mock 注入非法通道名。
