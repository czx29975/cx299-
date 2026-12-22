# M7 意图（2026-12-22）

在「SOS 能通」之外补一层日常平安：
1. 签到：老人语音说「我很好/我没事/挺好的…」或点「我很好 · 签到」按钮 → `checkins` 落库（UTC ISO8601 + source）；家属可设签到时间（`elders.checkin_time/checkin_enabled`）。
2. 到点未签到只表示「未确认安全」：`jobs.scan_checkin()` 建 warn 工单，标题/详情/接口文案明确「未确认安全，不等于发生危险」，绝不写「老人安全/已安全」。
3. 守护模式：`normal/away/hospital/paused`；非 normal 时「静默检测」（用药超时提醒、长时间无动静、设备失联、签到提醒）全部不误报；**SOS 建单与后续升级不受影响**。
4. 模式变更写审计 `guard_mode.change`（from/to，不记 note 原文以免泄露住院原因等健康信息）；签到写 `checkin.create`。
5. 老人端页面加一键签到按钮；SOS 按钮副标题同步去掉「通知家人和社区」的夸大承诺。
