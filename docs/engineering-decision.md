# 关键工程决策：SOS 工单与通知任务如何落库（M2，2026-12-22）

## 背景
SOS 求助的核心承诺是「不丢单」。旧实现是：`create_alert()` 先 `INSERT alerts`，提交后再开两个后台线程去推企业微信/短信，失败只写 `notify_logs`。问题：
1. 工单落库成功、通知线程还没来得及跑就崩溃/重启 → 工单在，但没有任何待发的通知痕迹；
2. 进程退出、网络失败、网关未配置混在 `notify_logs` 里，无法区分「没发」「发失败」「已送达」；
3. 重试靠线程内逻辑，重启即丢；同一秒重复按 SOS 会建多张单。

## 两个方案

### 方案 A：SOS 与通知任务在同一个 SQLite 事务里落库（采纳）
- 一个 `BEGIN IMMEDIATE` 事务内：`INSERT alerts` → `INSERT alert_events` → `INSERT notify_tasks`（每位受众 × 每个通道一行）→ 提交。
- 提交后立刻（或由后台 jobs 循环）扫描 `notify_tasks` 里到期的 `pending` 行去发送；发送结果只更新任务行。
- 同一老人 120 秒内已有未结案 SOS → 不建新单，只追加「重复求助」事件，返回 `deduplicated=true`。

**优点**
- 原子性：要么工单 + 全部任务都在，要么都不在（测试用 CHECK 违规做故障注入验证无半成品）。
- 可恢复：任务在库里，进程重启后 `pending` 行继续被处理（测试 `test_14`）。
- 状态可审计：`pending/delivered/failed/skipped` 四态 + `attempts/last_error/next_attempt_at`，界面只能照实显示，不会把「已建任务」说成「已通知到人」。
- 不引入 Redis/MQ，符合「Python+SQLite」约束；SQLite 单机写入串行，SOS 频率极低（每人几分钟一次），无性能顾虑。

**缺点 / 代价**
- 建单事务里多写 4 行，事务稍长（毫秒级，可接受）。
- 发送逻辑必须幂等：同一任务可能被 jobs 循环与 `kick()` 同时处理；用 `WHERE status='pending'` 的条件更新和唯一 `dedupe_key` 兜底，最坏情况是同一通道多试一次（不小于「丢通知」的风险）。
- 通道能力（短信/企微）必须在发送时实时判断，未配置就 `skipped` 并写明「未配置，未发送」，避免虚报。

### 方案 B：先建 SOS，提交后用异步任务/补偿扫描建通知任务（未采纳）
- 优点：建单事务更短；通知失败不影响建单。
- 缺点：提交与建任务之间存在崩溃窗口，必须再引入补偿扫描（扫「没有任务行的 SOS」），否则会丢通知；补偿扫描本身要防并发、要处理「工单已关闭但任务未建」等边界，复杂度反而更高；而且中断期间无法向界面解释「通知到底有没有排上」。
- 评审结论：**放弃 B**。在单机 SQLite 场景下，B 的事务时长优势没有意义，可靠性更差。

## 状态语义（写入 `docs/SCHEMA_CONTRACT.md`）
- `notify_tasks.status`：`pending`（排队/等待重试）、`delivered`（通道确认；inapp 仅表示「系统内列表可见」）、`failed`（重试耗尽，带 `last_error`）、`skipped`（通道未配置/无联系人，**没有发送**）。
- `delivered` **不等于**「有人看过、有人接单、有人到场」；ACK 与到场是 M3 的独立表与字段。
- 单次尝试上限 `max_attempts=2`（inapp 为 1）；失败后 `next_attempt_at` 递增 30s；重试耗尽落 `failed`。

## 影响范围
`app/notify_tasks.py`（新）、`app/db.py`（新表）、`app/service.py`（`create_sos`）、`app/server.py`（`/api/sos`、工单详情 `delivery`）、`app/ai.py`（语音 SOS）、`app/jobs.py`（每轮处理到期任务）。
