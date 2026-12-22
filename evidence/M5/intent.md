# M5 意图（2026-12-22）

为所有关键动作留下可复核的操作审计：
- 覆盖：SOS 创建、重复触发（合并）、通知任务投递成功/失败/未发送（skipped）/重试、ACK 创建与重复、接单/到场/结案/重开、超时待升级、守护模式变更（M7 接入）；
- 每条记录：谁（actor_id/name/role，系统为 system）、何时（UTC ISO8601 + 本地展示）、做了什么（action）、对象（target_type/target_id/elder_id）、结果（result）、非敏感说明（detail）；
- 绝不记录：密码、验证码、分享码/token、手机号全号、症状/病情原文、结案结果原文；
- 社区端可查（`GET /api/console/audit` + 值守台「审计」按钮），老人/家属不可查。
