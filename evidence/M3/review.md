# M3 审查（2026-12-22）

审查者：**AI 自检**；用户本人审查：待审查；Muse：待验收。

- [x] ACK 身份/角色/时间：`test_20` 校验 audience/role/user_id 与 ISO8601 UTC 的 `acked_at`，以及工单仍是 pending、无 accepted_at（ACK ≠ 接单）。
- [x] 防覆盖与并发：`test_21` 同账号二次、第二家属账号均 `already=True` 且原行不变；`test_22` 两个社区会话 barrier 并发，DB 仅 1 行、仅 1 个非 already。
- [x] 结案必填：`test_23` 空体/空白 400、正常结果 200 并落 `close_result`；结案后 ACK 400 且无 ACK 行；重复结案 400。
- [x] 超时升级不虚报：`test_24` 断言 `timeout_unacked`、仍 pending、事件含「待升级/尚未联系到任何人」且不含「已通知到/已联系到人」；重复扫描不重复写事件。
- [x] 已 ACK 不升级：`test_25`。
- [x] 越权：`test_26` 401/403/404 全覆盖。
- [x] 回归：原 7 项冒烟 + M2 6 项仍通过（共 13 项 OK）。
- 说明：测试 `test_21` 首次运行用了主测试家属（不同 elder）导致 404，属测试写错账号，已改为目标老人的家属重新登录后通过；实现未放宽任何归属校验。
- 遗留（不阻塞）：旧 `service.escalate_alert` 里的 `notify.send_async` 与 `run_escalation` 的电话外呼仍走独立旧路径（未配置网关时只留失败日志），M4 会统一能力提示；审计记录在 M5 接入。
