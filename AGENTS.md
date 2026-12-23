# AGENTS.md — 安语项目协作须知（2026-12-22）

## 1. 项目意图
「安语」是面向居家养老的语音求助系统：老人说一句话或按一下，工单落库 → 持久化通知任务 → 家属/社区在系统内确认收到（ACK）→ 超时待升级 → 人工到场、填写结果结案。**目标不是做功能堆砌，而是让「求助不丢、不虚报、不越权」可验证。** 后端仅 Python 3.10+ 标准库 + SQLite；不引入 Redis/消息队列/微服务/大型 ORM/前端框架。

## 2. 三不原则（必须遵守；详见 `docs/THREE_NO_RULES.md`）
1. **不虚报求助成功**：工单已创建 ≠ 任务已落库 ≠ 通道已送达 ≠ 有人 ACK/接单/到场。只有 `notify_tasks.status=delivered` 才是通道确认（inapp 仅=系统内可见）；短信/语音/企微未配置时必须是 `skipped` + 「未配置，未发送」，界面/接口/文档不得写「已通知/已叫人」。老人端只有服务端返回 `alert_id` 才显示「已提交」，断网/失败提示「没发出去」。
2. **不让 AI 替代医疗与紧急责任**：不诊断、不开药、不调剂量；AI 不自动关 SOS（`SOS_CLOSE_KEY` 默认关且不应打开）、不代替点 ACK/到场/结案、不宣布「老人安全」；未签到只写「未确认安全」。
3. **不越权、不泄露、不破坏真实数据**：老人/家属只能访问自己 `elder_id` 的数据（跨户 403/404）；审计不记密码/验证码/分享码/病情原文/结案结果原文；测试只用临时库（`ANYU_DB_PATH`）与虚构账号；动手前备份 `app/data/anyu.db`；不改现有账号密码；提交排除数据库/证书/密钥；既有线上完整链接（含分享码）原样保留。

## 3. 关键接口（均 JSON；除标注外需登录）
| 接口 | 说明 |
|---|---|
| `POST /api/auth/login`、`/api/auth/sms_login`、`/api/auth/register`、`/api/auth/reset` | 登录/注册/重置；短信未配置时公网模式拒绝发码 |
| `POST /api/sos` | 建 SOS + 4 条通知任务（family inapp/sms、community inapp/wecom），120s 内重复合并；返回 `deduplicated/tasks_created/delivery` |
| `GET /api/alerts`、`GET /api/alerts/{id}` | 工单列表/详情（含 `delivery` 摘要、`acks`、`events`）；家属/老人仅自家 |
| `POST /api/alerts/{id}/ack` | 家属/社区各自 ACK（先到先得、不覆盖、不改变工单状态） |
| `POST /api/alerts/{id}/close` | 结案必填 `result`（兼容旧 `note`），落 `close_result`；已结案拒绝 |
| `POST /api/alerts/{id}/{accept,arrive,reopen,note}` | 接单/到场/重开/时间线备注（归属校验） |
| `GET /api/capabilities` | 四个通道可用性 + `delivery_mode` + `notice`（前端横幅依据） |
| `GET /api/console/audit` | 仅社区/管理员；支持 `limit/action/elder_id`；`at` 为 UTC ISO8601，另给 `at_local` |
| `POST /api/checkin`（仅 elder）、`GET /api/checkin/status`、`POST /api/checkin/schedule` | 平安签到/状态/签到计划（family/community/admin） |
| `GET|POST /api/guard/mode` | 守护模式 normal/away/hospital/paused；写入需 family/community/admin |
| `GET /api/health` | 公开健康检查：`llm` 是否配置、`sms` 模式（不含敏感信息） |
| 其它：`/api/meds`、`/api/contacts`、`/api/messages`、`/api/vitals`、`/api/consents`、`/api/chat`、`/api/console/*` | 均按 `resolve_elder/single_elder` 做归属校验 |

## 4. 关键文件
- `app/server.py`：HTTP 路由、静态白名单、`need_elder/resolve_elder/scoped_*` 归属校验（唯一入口）。
- `app/service.py`：业务逻辑；`create_sos`（同事务建单+任务+审计）、`ack_alert`、`scan_ack_timeouts`、`close_alert`（必填结果）、签到与守护模式。
- `app/notify_tasks.py`：持久化通知任务（`pending/delivered/failed/skipped`、重试、能力判断、摘要）。
- `app/audit.py`：审计（`audit_logs`，`scrub` 抹手机号/凭据）。
- `app/db.py`：SCHEMA + MIGRATIONS + `SCHEMA_VERSION=2` + `db.init()`（幂等）。
- `app/sms.py`、`app/notify.py`、`app/tunnel.py`：短信网关/通知通道/隧道（隧道开启强制公网、禁回显验证码）。
- `app/timefmt.py`：UTC ISO8601 工具（新表统一使用）。
- `scripts/sync_cloud.py`（app→cloud 同步，排除 data/certs/config/临时文件，统一 LF）、`scripts/migrate_db.py`（backup/migrate/rollback/status）、`scripts/verify_baseline.py`。
- `tests/`：`_util.py` 公共设施；`test_smoke.py`（7，含首批越权）、`test_safety.py`（24，M2-M7）、`test_schema_contract.py`（6，M6）、`run_all.py`（全量入口）。
- `docs/`：`acceptance-contract.md`、`THREE_NO_RULES.md`、`engineering-decision.md`、`SCHEMA_CONTRACT.md`、`pending-manual.md`、`retrospective.md`、`environment-baseline.md`。
- `evidence/M0..M8/`：五段证据（intent/ai-proposal/review/test-result/decision）。

## 5. 运行与测试命令
```bash
cd D:/AI语音养老服务助手
python app/server.py                      # 或双击 启动安语.cmd；首次访问走 /setup.html
python tests/test_smoke.py -v             # 7 项：初始化/登录/跨户/SOS/静态白名单
python tests/test_safety.py -v            # 24 项：M2-M7 安全与可靠性
python tests/test_schema_contract.py -v   # 6 项：契约/迁移幂等/备份回滚
python tests/run_all.py                   # 全量（独立子进程+独立临时库）
python scripts/verify_baseline.py         # 干净环境启动→三端登录→SOS
python scripts/sync_cloud.py              # 预览 app→cloud 差异；--apply 才写入
python scripts/migrate_db.py status|backup|migrate|rollback --backup <file> [--db <path>]
```
测试永不触碰 `app/data/anyu.db`：`tests/_util.py` 在导入前把 `ANYU_DB_PATH` 指向临时目录。

## 6. 禁止事项（写代码/提交/评审时）
- 禁止 `git add .`、`git add -A`、`git reset --hard`、`git clean -fd`、`git restore .`；只暂存本里程碑明确文件；`git restore <单个文件>` 仅用于明确误改。
- 禁止改写已有提交历史；禁止把数据库、证书、`*.key` 写进代码/文档/提交；既有线上完整链接（含分享码）原样保留在 `README.md`、`index.html`、`app/net_info.py`、`app/server.py`、`cloud/`，不要删除或改成占位符，也不要再扩散到其它文件/日志；禁止提交 `app/data/`、`cloud/data/`、`app/certs/`。
- 禁止用 mock/假数据冒充真实送达或外部服务；测试中的故障注入（非法通道、死端口、patch 规格）只能用于验证失败路径，且 result 必须标真实。
- 禁止修改测试预期来掩盖缺陷；禁止把未发生的事（同伴反馈、MR、盲测、网关送达）写成已完成。
- 禁止让 AI 自动结案 SOS；禁止新增「已通知家属/已有人接单/老人安全」等无依据文案。
- 禁止在公网/隧道模式回显验证码；禁止新增静态页面绕过白名单。

## 7. 改动流程
先备份数据库 → 在临时库写/跑测试 → 小步原子提交（`feat(Mx): …`）→ 更新 `evidence/Mx/` 五件套（review 如实标注审查者）→ 该里程碑全绿再进下一个 → 最后 `scripts/sync_cloud.py --apply` 同步（不覆盖 `cloud/config.json` 与 `cloud/data/`）→ 全量回归通过才打 tag。
