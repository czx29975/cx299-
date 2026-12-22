# M2 意图（2026-12-22）

把 SOS 从「先建单、再 fire-and-forget 通知」改成可恢复、可解释的持久化流程：
1. 先用双方案比较决定落库方式（成文 `docs/engineering-decision.md`）；
2. SOS 工单与通知任务同 SQLite 事务落库，事务失败不留半成品；
3. 通知任务表 `notify_tasks`：家属/社区独立记录，每个通道一行，明确状态语义（pending/delivered/failed/skipped）、有限重试、失败原因；
4. 同一老人 120 秒内未结案 SOS 去重；重启后可继续处理 pending 任务；
5. 不虚报：未配置的短信/企微任务必须是 `skipped` 并写明「未配置，未发送」。
