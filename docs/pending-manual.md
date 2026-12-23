# 待人工事项清单（未发生，不得伪造）

> 本文件集中记录**需要真人/外部系统完成**的事项。截至 2026-12-22 全部未发生；任何文档、报告不得把它们写成已完成。

## 一、需要外部账号/人工开通（代码只做能力状态与接口边界，不假装接通）
| 项 | 当前状态（代码证据） | 需要准备什么 | 配好后的验收方式 |
|---|---|---|---|
| 短信网关 | 未配置；`sms.provider_ready()=False`，托管模式 `mode=none`，本地仅回环可回显 dev_code；SOS 的 `sms` 任务为 `skipped`（「短信网关未配置，未发送」） | 阿里云或腾讯云短信：AccessKey/Secret、短信签名、注册/登录/重置/告警模板 ID；在社区端「短信」页填写 | 配好后用测试号码触发 `/api/sms/test`，再建一条 SOS 看 `notify_tasks` 的 sms 行是否 `delivered` 且 `sms_sends` 有回执 |
| 语音外呼 | 未配置；`notify.voice_ready()=False`；`/api/capabilities` 中 `voice.available=false` | 阿里云语音服务：AK/Secret、主叫号码、TTS 模板；社区端「语音外呼」填写 | 用测试号码跑一次真实外呼，核对 `call_logs` 与 `notify_logs` 回执 |
| 大模型 Key | 未配置；`/api/capabilities` 无 llm；`/api/health` 的 `llm=false`；AI 走本地规则 `local_intent` | 任意 OpenAI 兼容服务（DeepSeek/通义/智谱等）的 API Key、base_url、model；`ANYU_LLM_KEY` 或社区端「大模型」填写 | 社区端「测试连接」返回真实回复，且 `chats.ai_mode=llm` |
| 企业微信 webhook | 未配置；`wecom` 任务 `skipped`（「企业微信 webhook 未配置，未发送」） | 值守群机器人 webhook 地址；社区端「通知」填写 | 建 SOS 后群内应真的收到消息（由人确认，不代填） |

## 二、需要真人做的事
1. **同伴试用反馈**：找 1-2 位同学按 README 实际走一遍（注册→登录→SOS→ACK→结案），记录原话与问题；本轮未发生。
2. **GitLab MR**：当前仓库是 GitHub 远程 `czx29975/cx299-`，没有校内 GitLab 实例与 MR；如需 MR 评审需人工迁到校方 GitLab 并开 MR。
3. **README 独立盲测**：找一位没看过代码的人只照 README 在本机跑起来并计时；本轮只做了脚本化的「干净环境」验证（`scripts/verify_baseline.py`），**不是**人类盲测。
4. **现场实操**：没有在真实社区/老人家里试运行；也没有做过 20 户 × 3 个月的试点。
5. **浏览器离线点验**：老人端 `navigator.onLine=false` 与请求失败的提示已通过代码静态测试，但未用真实手机飞行模式/无头浏览器实测断网界面。
6. **物理 SOS 按钮采购/接入**：仅软件按钮与语音触发；硬件（雷达/可穿戴/物理按钮）未采购、未接入。
7. **语音外呼旧路径整合**：`service.escalate_alert`/`service.run_escalation` 仍走旧的 `notify.send_async/call_async`，未纳入 `notify_tasks` 任务表；外呼相关文案已改诚实，但任务化留待后续。
8. **旧表时间格式迁移**：新表已 UTC ISO8601；旧表（alerts/meds/messages 等）仍是东八区墙钟字符串，属契约例外，迁移方案见 `docs/SCHEMA_CONTRACT.md §3`，本轮不做。

## 三、涉及线上/正式环境的操作（本轮刻意未做）
1. **演示账号密码轮换**：`13800000001/2/3`（以及正式库里更早的 133…/144… 两个账号）仍为旧密码，需人工改密码/换合规手机号。本轮测试仅用临时库虚构账号，未改正式库任何账号。
2. **线上分享码轮换（可选评估）**：分享码已按要求原样保留在完整链接中（README/index/app/cloud）；但历史提交 `78f1403` 曾公开过该码且仓库公开，仍建议人工评估是否到托管平台重新生成；如轮换，再同步更新完整链接或通过 `ANYU_SHARE_CODE` 注入。
3. **正式库首次迁移**：M2-M7 的新表/新列会在服务启动时由 `db.init()` 幂等补齐；正式库 `app/data/anyu.db` 本轮**未迁移**（只在副本演练，见 evidence/M6）。上线前建议先 `python scripts/migrate_db.py backup` 再启动/执行 `migrate`。
4. **托管实例重新部署**：M8 的 `scripts/sync_cloud.py --apply` 只更新本地 `cloud/`；公网实例需人工用新 `cloud/` 重新部署后修复才生效。

## 四、未发生的“流程性证据”
- 同伴/用户本人审查：本轮 `evidence/M*/review.md` 审查者均为 **AI 自检**，用户与 Muse 仍为「待审查/待验收」。
- 独立盲测、GitLab MR、现场实操、短信/语音/企业微信真实送达记录：均不存在，不得补写。
