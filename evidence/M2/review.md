# M2 审查（2026-12-22）

审查者：**AI 自检**；用户本人审查：待审查；Muse：待验收。

- [x] 双方案比较先于实现成文，取舍理由具体（崩溃窗口、补偿复杂度、SQLite 单机写串行）。
- [x] 同事务：`test_13` 用非法通道触发 CHECK 失败，断言 alerts/alert_events/notify_tasks 数量前后一致；移除故障后同一方法可正常建单。
- [x] 不虚报：`test_10` 断言短信/企微任务 `skipped` 且 `last_error` 含「未配置」；`delivery.note` 明确 delivered 不代表已有人接单。
- [x] 去重：`test_11` 复核 120s 内重复 SOS 返回同一 alert_id、tasks_created=0、事件表出现「重复求助」。
- [x] 重试终止：`test_12` 第一次尝试后 pending+attempts=1+last_error+next_attempt_at；拨快时间后第二次失败→failed(attempts=2) 且有原因。
- [x] 重启恢复：`test_14` 直接调事务建单（不触发异步），库里 4 条 pending，只靠 `process_due` 完成。
- [x] 回归：`tests/test_smoke.py` 7 项仍 OK。
- 说明：测试过程中两次修正测试自身的预期/写法（唯一键用例一开始插了不冲突的 key；`delivery.note` 文案断言）——修改的是测试写法与文案使其与设计一致，未降低对缺陷的检出；`notify_tasks` 的 `INSERT OR IGNORE` 会吞掉 CHECK 违规，属于实现缺陷，已在 `insert_tasks` 改为普通 `INSERT`，由事务回滚兜底。
- 遗留：ACK、升级、审计在 M3/M5；旧 `service.escalate_alert` 里仍有一处「自动通知社区值班与家属」的措辞待在 M3 一并修正。
