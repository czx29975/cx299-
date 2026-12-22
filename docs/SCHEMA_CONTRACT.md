# 数据契约（Schema Contract，M6，2026-12-22）

本文件是 `app/data/anyu.db` 的字段命名、状态枚举与时间格式契约。任何接口/迁移/测试以此为准；`tests/test_schema_contract.py` 用契约测试锁定下表（可重复执行）。

## 1. 命名约定
- 表名/列名一律 `snake_case` 单数或复数语义表（`alerts`、`notify_tasks`、`alert_acks`、`audit_logs`）。
- 主键统一 `id INTEGER PRIMARY KEY AUTOINCREMENT`；外键统一 `<实体>_id`（`elder_id`、`alert_id`、`user_id`）。
- 时间列统一后缀 `_at`（`raised_at`、`created_at`、`acked_at`、`escalated_at`、`delivered_at`、`next_attempt_at`）；只有日期语义用 `_day` 或 `*_hhmm`。
- 布尔值统一 `INTEGER 0/1`（`active`、`can_call`、`watch`、`share_health`、`verified`）。
- 敏感数据不落审计表：`audit_logs.detail` 只允许结构化元信息（`audience/channel/attempts/state/source`）。

## 2. 状态枚举（代码 + DB CHECK 双约束，新增值必须同步改本表与测试）
| 表.列 | 取值 | 说明 |
|---|---|---|
| `users.role` | `elder` `family` `community` `admin` | 角色；DB CHECK 约束 |
| `alerts.status` | `pending` `accepted` `arrived` `closed` | 待处理 / 已接单 / 已到场 / 已结案（"接单"只在 accept 接口改变） |
| `alerts.level` | `sos` `warn` | 代码层枚举；`sos` 才进入升级与 ACK 超时流程（DB 未加 CHECK，迁移前先核对存量） |
| `alerts.escalation_state` | `NULL` `timeout_unacked` | 仅表示「超时无人确认收到，待升级」；**不代表已通知任何人** |
| `notify_tasks.audience` | `family` `community` | 两个受众独立记录任务；DB CHECK |
| `notify_tasks.channel` | `inapp` `sms` `wecom` | 语音外呼不走任务表（旧外呼路径，能力状态单独报告）；DB CHECK |
| `notify_tasks.status` | `pending` `delivered` `failed` `skipped` | `delivered` 仅通道确认（inapp=系统内可见）；`skipped`=未发送（通道未配置/无联系人）；DB CHECK |
| `alert_acks.audience` | `family` `community` | `UNIQUE(alert_id, audience)`：同一受众先到先得；DB CHECK |
| `alert_acks.role` | `family` `community` `admin` | 实际确认人角色 |
| `audit_logs.action` | 见 `app/audit.py` 的 `ACTIONS` | `sos.create` `sos.duplicate` `notify.delivered` `notify.failed` `notify.skipped` `notify.retry` `ack.create` `ack.duplicate` `alert.accept` `alert.arrive` `alert.close` `alert.reopen` `escalation.timeout` `guard_mode.change` `checkin.create` |

## 3. 时间格式契约
**目标态**：存储 UTC、传输 ISO8601、展示本地（东八区）。
- **新表/新列（M2 起）已按目标态执行**：`notify_tasks.{created_at,updated_at,delivered_at,next_attempt_at}`、`alert_acks.acked_at`、`audit_logs.at`、`alerts.{ack_at,escalated_at}` 一律 `YYYY-MM-DDTHH:MM:SSZ`（UTC，秒级），由 `app/timefmt.py` 唯一生成/解析；`/api/console/audit` 的 `at_local` 为东八区展示值。
- **旧表/旧列（历史遗留，本轮不改写存量）**：`alerts.raised_at/accepted_at/arrived_at/closed_at`、`alert_events.at`、`meds`/`med_logs`/`vitals`/`messages`/`chats`/`symptoms`/`notify_logs` 等仍是「东八区本地墙钟字符串」`YYYY-MM-DD HH:MM:SS`（`db.now()`），前端直接展示（本身就是本地时间）。
- **为什么不在 M6 一次性迁移旧列**：全库 20 张旧表、数百处读写与比较都依赖该格式；一次性改写属大重构，风险远高于收益，且会破坏现有数据与已上线实例。处理策略：新数据用新契约，旧列冻结格式并在文档显式标注为契约例外；混用只发生在「同一行的旧列 vs 新列」，代码中两种格式不互相比较（超时判断仍只用 `raised_at`）。
- **迁移计划（未做，登记为待办）**：大版本升级时按表迁移旧列到 UTC ISO8601（新增列→双写→回填→切换→下线旧列），迁移脚本须先备份并可回滚（`scripts/migrate_db.py` 已具备该能力）。

## 4. 关键表清单
| 分类 | 表 | 归属里程碑 |
|---|---|---|
| 基础 | `elders` `users` `sessions` `settings` `consents` `bind_codes` | 既有 |
| 业务 | `meds` `med_logs` `vitals` `messages` `symptoms` `chats` `heartbeats` `elder_contacts` `call_logs` `duty_runs` | 既有 |
| 告警 | `alerts` `alert_events` | 既有 + M3 新列（`ack_*` `escalation_state` `escalated_at` `close_result`） |
| 通知（新） | `notify_tasks` | M2 |
| 确认（新） | `alert_acks` | M3 |
| 审计（新） | `audit_logs` | M5 |
| 短信 | `sms_codes` `sms_sends` `captchas` `notify_logs` | 既有 |
| 签到/守护（M7 新增，见 M7 提交） | `checkins` `guard_modes`（`elders` 新列 `checkin_*` ） | M7 |

## 5. 迁移规则（`scripts/migrate_db.py`）
1. **先备份**：`migrate` 前自动写 `data/backups/anyu-pre-migrate-<时间戳>.db`（不覆盖同名，追加序号）。
2. **幂等**：只 `CREATE TABLE/INDEX IF NOT EXISTS` 与 `ALTER TABLE ADD COLUMN`（按 `PRAGMA table_info` 缺失才加）；第二次执行新增表、补列均为 0。
3. **不删旧数据**：不执行 DROP/UPDATE 存量行；`settings.schema_version` 记录当前契约版本（当前 `2`）。
4. **可回滚**：`rollback --backup <file>` 先把当前库另存 `pre-rollback-*`，再整库替换并清理 `-wal/-shm`；回滚会回到备份时刻的数据状态（备份后的新写入会丢失，执行前需确认）。
5. 代码启动时 `db.init()` 也执行同一套建表/补列，且写入 `schema_version`，保证未手工跑脚本的环境同样幂等。

## 6. 契约测试（`tests/test_schema_contract.py`）
- 表/列存在性：关键新表与新列按契约存在；
- CHECK 生效：插入非法 `users.role`、`notify_tasks.audience/channel/status`、`alert_acks.audience` 必须失败；
- 枚举实际取值 ⊆ 契约集合；
- 时间：新表写入值匹配 `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$`；旧 `alerts.raised_at` 匹配旧格式（显式例外）；`timefmt.local_display` 换算正确；
- 迁移幂等：在临时库上连续 migrate 两次，第二次新增表 0、补列 0、行数不变；
- 备份与回滚：备份文件内容等于源；插入新行后回滚，新行消失、更早数据仍在，且回滚前另存了 safety 备份。
