# M3 方案（AI 自拟，待人工复核）

- 新表 `alert_acks(id, alert_id, user_id, user_name, role, audience, acked_at, note, UNIQUE(alert_id,audience))`；`acked_at` 用 UTC ISO8601（`timefmt`）。
- `alerts` 新增列（通过幂等 MIGRATIONS）：`ack_at/ack_by/ack_by_name/ack_by_role/escalation_state/escalated_at/close_result`。
- `service.ack_alert()`：`BEGIN IMMEDIATE` 事务内查状态（不存在 404、已结案 400）、查已有 ACK（有则 already=True 返回原记录）、插入（唯一冲突兜底并发）、首条 ACK 回写 alerts 的 ack_*、写事件。API：`POST /api/alerts/{id}/ack`，角色限 family/community/admin，沿用 `scoped_alert` 做跨户 404。
- `service.scan_ack_timeouts()`：只扫 `level='sos'`、未结案、`ack_at IS NULL`、已过 `ACK_TIMEOUT_SEC=120` 且尚未标记的工单；条件 UPDATE 防重复；事件文案写清「仅系统标记，尚未联系到任何人」。`jobs` 循环每轮调用，并输出日志。
- `service.close_alert()` 要求 `note/result` 去空白后至少 2 字，否则拒绝；落 `close_result`。server 的 close 动作优先取 `result`，兼容旧前端 `note`。
- 旧 `jobs.scan_sos` 的措辞「自动通知社区值班与家属」改为「进入待升级状态（仅系统标记，不表示已联系到任何人）」。
- 测试：`test_safety.py` 新增 7 项（分别记录、重复不覆盖、并发、结案必填+结案后 ACK、超时标记、已 ACK 不升级、未授权）。
