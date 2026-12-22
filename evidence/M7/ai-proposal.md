# M7 方案（AI 自拟，待人工复核）

- 新表 `checkins(elder_id, at ISO Z, source, note)`、`guard_modes(elder_id PK, mode CHECK IN normal/away/hospital/paused, note, updated_at, updated_by* )`；`elders` 幂等补列 `checkin_time/checkin_enabled`。
- `service`：`guard_mode()/guard_silent_paused()/set_guard_mode()`（校验模式→upsert→audit，detail 只写 from/to）、`checkin()/last_checkin()/checked_in_today()/checkin_status()/set_checkin_schedule()`；`checkin_status` 用东八区日期判断今天、返回 `state` 与诚实 `message`；`checked_in_today` 时优先 `state=done`（即使未设计划）。
- `jobs`：`scan_meds/scan_inactivity/scan_heartbeat/scan_checkin` 开头判断 `guard_silent_paused()` 则跳过；`scan_checkin` 到点未签到且当天未建单才建 warn 工单（source=checkin），文案含「未确认安全/不等于发生危险」。SOS 路径（`create_sos`、`scan_sos`、`scan_escalation`）不加判断。
- `ai.local_intent`：「我很好/我没事/好着呢…」记签到并回复「好，我记下了：今天您说『我很好』」，不打任何「已通知」。
- 接口：`GET /api/checkin/status`、`POST /api/checkin`（仅 elder 本人）、`POST /api/checkin/schedule`（family/community/admin）、`GET|POST /api/guard/mode`（读所有角色，写 family/community/admin），全部走 `resolve_elder/single_elder` 归属校验。
- 前端：`elder.html` 增加「平安签到」卡片与 `#checkinBtn`；`elder.js` 点击 POST `/api/checkin` 更新状态标签并 toast；SOS 副标题改「向系统提交求助」。
- 测试 4 项（test_50-53）：语音+按钮签到与家属越权；签到计划/到点提醒/已签到不提醒 + 文案；守护模式抑制用药提醒/签到提醒 + SOS 照常建单 + 恢复正常后提醒回来；守护模式权限与审计不含住院备注原文。测试中对时间窗无需 mock：用药/签到提醒不依赖小时窗，扫描直接调用。
