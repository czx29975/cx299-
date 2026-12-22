# M5 方案（AI 自拟，待人工复核）

- 新表 `audit_logs(at, actor_id, actor_name, actor_role, action, target_type, target_id, elder_id, result, detail)`，`at` 为 UTC ISO8601；索引按时间/动作/对象。
- `app/audit.py`：`log(action, actor, target_type, target_id, elder_id, result, detail, conn=None)` 支持传入业务事务连接（SOS 创建/重复、ACK、升级标记与业务同提交）；`scrub()` 把手机号与 `密码/验证码/token/分享码` 类键值抹掉；`recent(limit, action, elder_id)` 附带 `at_local`。
- 接入点：`service.create_sos`（sos.create/sos.duplicate）、`notify_tasks._mark`（notify.delivered/failed/skipped/retry，detail 仅 audience/channel/attempts/原因）、`service.ack_alert`（ack.create/ack.duplicate）、`accept/arrive/close/reopen`（仅记结果长度不复制结案原文）、`scan_ack_timeouts`（escalation.timeout + only_marked=1）。
- 接口：`GET /api/console/audit?limit=&action=&elder_id=` 仅 community/admin；前端 `console.html` 顶栏加「审计」按钮，弹窗表格展示最近 100 条。
- 测试 3 项：全生命周期动作齐全且无敏感内容；越权 401/403；重复触发与超时升级审计。
