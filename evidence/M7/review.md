# M7 审查（2026-12-22）

审查者：**AI 自检**；用户本人审查：待审查；Muse：待验收。

- [x] 签到入口：`test_50` 校验语音（checkin 动作 + checkins.source=voice + ISO Z）、按钮接口（source=button）、家属代签 403、老人端页面存在 `#checkinBtn` 且 SOS 副标题不再写「通知家人和社区」。
- [x] 签到计划与诚实文案：`test_51` 非法时间 400；合法设置后 `state=missing` 且 message 含「未确认安全/不等于发生危险」；`scan_checkin` 只建 1 条 warn 工单（标题「今日尚未签到确认」、detail 同口径、pending）；重复扫描不重复建；已签到老人不建单。
- [x] 守护模式：`test_52` 非法模式 400；hospital 下 `scan_meds` 不建用药提醒但 SOS 仍建单（deduplicated=false）；恢复 normal 后 `scan_meds` 建单；away 下不建签到提醒、normal 后建单。SOS 全链路不读 guard 状态（代码审查 + 测试）。
- [x] 权限：`test_53` 别家家属 GET/POST 403（`elder_id` 指向他人）；老人本人改守护模式 403；匿名 401；社区 GET 200。
- [x] 审计：guard_mode.change ≥2 条且 detail 只有 from/to；住院备注原文「住院隐私诊断内容XYZ」不在审计中；checkin.create 存在且 detail 含 source。
- [x] 回归：smoke 7 + safety 24 + schema 6 全过；`node --check elder.js` 通过。
- 说明：测试初跑发现实现问题——未设签到计划但当天已签到时应为 done（已改为 done 优先）；另修正测试字段层级（`/api/checkin` 返回的 checkin_status 在 `status` 下）。一次全量运行时曾偶发 500（test_20），随后连续两次全量运行均未复现，已记录观察；M8 全量回归将继续验证稳定性。
- 限制：`scan_checkin` 依赖服务器本地时区与 `db.now_dt()` 的小时窗口逻辑（到点判断用 `db.now_dt()`），未做时区可配置；`inactivity/heartbeat` 在午夜间窗的行为沿用旧逻辑未改。
